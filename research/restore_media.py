"""Resolve only the named recovery paths to whole disks reported by macOS."""
from functools import cache
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import sys


class MediaUnverified(ValueError):
    pass


DISK_ID = re.compile(r'disk[0-9]+(?:s[0-9]+)*')
PHYSICAL_BUSES = {'Apple Fabric', 'PCI-Express', 'SATA', 'USB', 'Thunderbolt', 'Secure Digital', 'FireWire', 'SAS'}


def _volume(path):
    path = Path(path).resolve(strict=True)
    device = path.stat().st_dev
    output = subprocess.check_output(['/bin/df', '-P', str(path)], timeout=10, stderr=subprocess.DEVNULL)
    rows = output.splitlines()
    if len(rows) != 2 or not rows[1].split():
        raise MediaUnverified('Cannot identify one mounted volume')
    node = os.fsdecode(rows[1].split()[0])
    match = re.fullmatch(r'/dev/(disk[0-9]+(?:s[0-9]+)*)', node)
    if not match:
        raise MediaUnverified('Local block device required')
    info = os.stat(node)
    if not stat.S_ISBLK(info.st_mode):
        raise MediaUnverified('Mount and device node differ')
    if info.st_rdev != device:
        # The sealed macOS system snapshot can share the Data st_dev while df
        # reports its own block device. Cross-check its mounted snapshot root.
        record = _info(match[1])
        mount = record.get('MountPoint')
        if (record.get('APFSSnapshot') is not True or not isinstance(mount, str) or not os.path.isabs(mount)
                or not path.is_relative_to(Path(mount)) or os.stat(mount).st_dev != device):
            raise MediaUnverified('Mount and device node differ')
    return match[1]


def _info(disk):
    if not isinstance(disk, str) or not DISK_ID.fullmatch(disk):
        raise MediaUnverified('Invalid device identifier')
    raw = subprocess.check_output(['/usr/sbin/diskutil', 'info', '-plist', disk], timeout=10, stderr=subprocess.DEVNULL)
    record = plistlib.loads(raw)
    if not isinstance(record, dict) or record.get('DeviceIdentifier') != disk:
        raise MediaUnverified('Disk information changed')
    if record.get('RAIDMaster') or record.get('RAIDSlice') or record.get('CoreStorageLogicalVolumeUUID'):
        raise MediaUnverified('Storage array requires independent identification')
    return record


def _backing(volume, info):
    record = info(volume)
    if record.get('FilesystemType') == 'apfs' or 'APFSContainerReference' in record:
        stores = record.get('APFSPhysicalStores')
        if not isinstance(stores, list) or not 1 <= len(stores) <= 32:
            raise MediaUnverified('APFS physical stores unavailable')
        if not all(isinstance(row, dict) and isinstance(row.get('APFSPhysicalStore'), str) for row in stores):
            raise MediaUnverified('Incomplete APFS physical store')
        members = [row['APFSPhysicalStore'] for row in stores]
    else:
        members = [volume]
    disks = set()
    for member in members:
        part = info(member)
        disk = member if part.get('WholeDisk') is True else part.get('ParentWholeDisk')
        if not isinstance(disk, str) or not re.fullmatch(r'disk[0-9]+', disk):
            raise MediaUnverified('Parent whole disk unavailable')
        whole = info(disk)
        if (whole.get('WholeDisk') is not True or whole.get('BusProtocol') not in PHYSICAL_BUSES
                or whole.get('VirtualOrPhysical') == 'Virtual'):
            raise MediaUnverified('Physical backing cannot be resolved')
        disks.add(disk)
    return frozenset(disks)


def sample(originals, copies):
    if sys.platform != 'darwin':
        raise MediaUnverified('macOS disk information required')
    if not originals or not copies:
        raise MediaUnverified('Original and copy paths are required')
    info = cache(_info)
    def locate(path):
        vol = _volume(path)
        record = info(vol)
        return vol, record.get('VolumeUUID'), _backing(vol, info)
    original = tuple(locate(path) for path in originals)
    copy = tuple(locate(path) for path in copies)
    source_disks = frozenset.union(*(row[2] for row in original))
    if any(source_disks & row[2] for row in copy):
        raise MediaUnverified('Original and copy share a reported whole disk')
    if any(row[2] != copy[0][2] for row in copy):
        raise MediaUnverified('Copy paths span different backing media')
    return original, copy
