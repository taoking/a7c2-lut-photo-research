"""Build and recheck a private, encrypted Astia25% recovery archive on macOS.

Only local private staging is writable. A copy on removable media is read only.
The verification digest must come from the original build, never from the copy.
"""
import argparse
from contextlib import closing
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import warnings

from lutphoto import captureevidence, captureinspect, slotbundle
from lutphoto.capturestore import _parent, _private, encoded
from research import restore_media, verify_restore_copy as check

RECORDS = {
    'material': 'j4-material-review-20261029/outcome.private.json',
    'acceptance': 'j4-compatibility-20261030/outcome.private.json',
    'selection': 'j5-astia25-slot1-20261101/selection-confirmed.private.json',
    'closeout': 'j5-astia25-slot1-20261101/outcome.private.json',
}
MAX_ARCHIVE = 1100 * 1024 * 1024


def _require(ok):
    if not ok:
        raise ValueError('Recovery archive inputs differ')


def _copy(source, target, limit):
    """Stream a regular file to a new name and detect replacement or short reads."""
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    digest = hashlib.sha256()
    with os.fdopen(fd, 'rb') as src:
        before = os.fstat(fd)
        _require(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= limit)
        with target.open('xb') as dst:
            os.fchmod(dst.fileno(), 0o600)
            remaining = before.st_size
            while remaining:
                block = src.read(min(remaining, 1024 * 1024))
                _require(block and dst.write(block) == len(block))
                digest.update(block)
                remaining -= len(block)
            dst.flush()
            os.fsync(dst.fileno())
        _require(not src.read(1) and captureinspect._stamp(before) ==
                 captureinspect._stamp(os.fstat(fd)) == captureinspect._stamp(os.lstat(source)))
    return digest.hexdigest()


def _snapshot(directory, target, limits):
    with closing(captureinspect._Reader(directory)) as reader:
        _require(reader.inventory == set(limits) | {'session.lock'})
        target.mkdir(mode=0o700)
        for folder in captureinspect.FOLDERS:
            (target / folder).mkdir(mode=0o700)
        for name in sorted(reader.inventory):
            raw, _ = reader.read(name, limits.get(name, 1), content=True)
            (target / name).touch(mode=0o600, exist_ok=False)
            (target / name).write_bytes(raw)
        reader.check()


def _review_records(root):
    records = {key: (root / (key + '.json')).read_bytes() for key in RECORDS}
    acceptance, selection, closeout = (captureinspect._json(records[key])
                                       for key in ('acceptance', 'selection', 'closeout'))
    _require(acceptance['node'] == 'J4' and acceptance['node_accepted'] is True
             and acceptance['prior_material_review_sha256'] == hashlib.sha256(records['material']).hexdigest())
    _require(closeout['state'] == 'ENDED_OWNER_BUNDLE_REVIEWED' and closeout['owner_closeout_confirmed'] is True
             and closeout['evidence_sha256']['selection-confirmed.private.json'] ==
             hashlib.sha256(records['selection']).hexdigest())
    _require(selection['owner_confirmed'] is True and selection['look'] == 'Astia')
    for row in (selection, closeout['result']):
        _require(row['display_name'] == 'Astia25%' and row['selected_slot'] == 1 and row['look_strength'] == 0.25)
    for field, name in [('selection', 'selection.json'), ('candidate', 'candidate.json'), ('table', 'correction.table')]:
        raw = (root / 'bundle' / 'source' / name).read_bytes()
        _require(selection[field + '_sha256'] == hashlib.sha256(raw).hexdigest())


def _stage(root, archive, capture, receipt, bundle, records):
    accepted, digest = captureevidence._read_receipt_with_digest(receipt)
    with slotbundle._open_bundle(archive, bundle) as (_, _, _, binding):
        pins = dict(receipt_sha256=digest, manifest_sha256=binding['bundle_manifest_sha256'],
                    review_sha256=binding['target_review_sha256'])
    check.verify(archive, capture, receipt, bundle, **pins)
    _require(_copy(receipt, root / 'receipt.json', 131072) == digest)
    _copy(archive, root / 'upstream.zip', 32 * 1024 * 1024)
    events = {f'events/{n:08d}.json': 16384 for n in range(accepted['journal']['records'])}
    _snapshot(capture, root / 'capture', captureinspect.MATERIALS | events)
    _snapshot(bundle, root / 'bundle', slotbundle.LIMITS | {slotbundle.MANIFEST: 131072})
    for key, relative in RECORDS.items():
        _copy(records / relative, root / (key + '.json'), 131072)
    _review_records(root)
    (root / 'pins.json').write_bytes(encoded(pins))
    return pins


def _apple_archive(root, encrypted, password, *, extract):
    # Pass an unlinked descriptor, never a password in argv, environment or stderr.
    _require(isinstance(password, bytes) and 12 <= len(password) <= 256 and not any(c in password for c in b'\0\n\r'))
    with tempfile.TemporaryFile(dir=root.parent) as secret:
        secret.write(password)
        secret.seek(0)
        fd = secret.fileno()
        subprocess.run(['/usr/bin/aa', 'extract' if extract else 'archive', '-d', root,
                        '-i' if extract else '-o', encrypted, '-password', f'/dev/fd/{fd}'],
                       pass_fds=(fd,), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=900, check=True)


def _readback(work, encrypted, password, expected_pins=None):
    root = work / 'readback'
    root.mkdir(mode=0o700)
    _apple_archive(root, encrypted, password, extract=True)
    pins = captureinspect._json((root / 'pins.json').read_bytes())
    _require(expected_pins is None or expected_pins == pins)
    report = check.verify(root / 'upstream.zip', root / 'capture', root / 'receipt.json', root / 'bundle', **pins)
    _review_records(root)
    return dict(report, encrypted_archive_checked=True, selection_and_closeout_checked=True)


def _private_workspace(path):
    path, parent = _parent(path)
    try:
        _private(os.fstat(parent), True)
    finally:
        os.close(parent)
    return path


def create(output, password, **sources):
    output = _private_workspace(output)
    if os.path.lexists(output):
        raise FileExistsError()
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        root = work / 'materials'
        root.mkdir(mode=0o700)
        pins = _stage(root, **sources)
        sealed = work / 'sealed.aea'
        _apple_archive(root, sealed, password, extract=False)
        checked = work / 'checked.aea'
        digest = _copy(sealed, checked, MAX_ARCHIVE)
        result = _readback(work, checked, password, pins)
        os.link(checked, output)
    return dict(result, archive_sha256=digest, distinct_backing_disks_reported_by_macos=False)


def verify(encrypted, password, digest, workspace, *, original=None):
    _require(re.fullmatch('[a-f0-9]{64}', digest))
    parent = _private_workspace(workspace / 'stage').parent
    if original is not None:
        before = restore_media.sample([original], [encrypted])
    with tempfile.TemporaryDirectory(dir=parent) as temp:
        work = Path(temp)
        if original is not None:
            _require(_copy(original, work / 'original.aea', MAX_ARCHIVE) == digest)
        checked = work / 'checked.aea'
        # Never feed unverified external bytes or a mutable external path to aa.
        _require(_copy(encrypted, checked, MAX_ARCHIVE) == digest)
        result = _readback(work, checked, password)
    if original is not None and restore_media.sample([original], [encrypted]) != before:
        raise ValueError('Storage topology changed')
    return dict(result, archive_sha256=digest, distinct_backing_disks_reported_by_macos=original is not None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest='command', required=True)
    build = commands.add_parser('create', allow_abbrev=False)
    for key in ('archive', 'capture', 'receipt', 'bundle', 'records', 'output'):
        build.add_argument('--' + key, type=Path, required=True)
    read = commands.add_parser('verify', allow_abbrev=False)
    read.add_argument('--encrypted', type=Path, required=True)
    read.add_argument('--digest', required=True)
    read.add_argument('--workspace', type=Path, required=True)
    read.add_argument('--original', type=Path, help='Also compare the local original archive and macOS physical disks')
    options = vars(parser.parse_args(argv))
    making = options.pop('command') == 'create'
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            password = getpass.getpass('恢复归档密码（12–256 字节） ').encode()
            if making:
                _require(password == getpass.getpass('再输入一次 ').encode())
        result = (create if making else verify)(password=password, **options)
    except (Exception, KeyboardInterrupt) as error:
        print(json.dumps({'classification': 'ARCHIVE_NOT_VERIFIED', 'reason': type(error).__name__}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
