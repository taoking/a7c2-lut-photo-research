"""Read-only positional settings comparison for complete service capture.

The BK4 format/field scope derives from pinned ma1co/QAQLeonard sources.
No settings values, role assertions or write objects leave this module.
"""
from dataclasses import replace
import hashlib
import struct

from . import bk4
from .capturehost import _scope_images

_ARRAY = 0x02cf0b6c
_TELEMETRY = 0x02cf0b6e


def _span(raw, image, key):
    """Locate an already structurally validated selected record, read only."""
    header, _ = bk4.image_header(raw, image.offset)
    group, local = key >> 16, key & 65535
    count, first = bk4.ENTRY.unpack_from(raw, image.offset + bk4.HEADER.size + group * bk4.ENTRY.size)
    if local >= count:
        raise ValueError('Selected property row absent')
    row = image.offset + bk4.HEADER.size + (header[4] + first + local) * bk4.ENTRY.size
    attr, pointer = bk4.ENTRY.unpack_from(raw, row)
    size = maximum = pointer >> 24
    at = pointer & 0xffffff
    if size == 0:
        size, maximum = struct.unpack_from('<HH', raw, image.offset + at)
        at += 4
    elif size == 255:
        size = maximum = struct.unpack_from('<H', raw, image.offset + at)[0]
        at += 2
    prop = image.records[key]
    if (attr, size, maximum) != (prop.attr, len(prop.data), prop.max_size):
        raise ValueError('Selected property layout differs')
    return at, size, maximum


def _normalize_alias(raw, images):
    """Exclude the existing telemetry bytes from one exact alias read only.

    BK4's legacy reset inference reads 13 bytes after the 13-byte 0xc0
    array. On this reviewed layout, bytes 3..6 are the SAME four bytes as
    the already excluded 0x02cf0b6e current value. Retain every other byte,
    including telemetry reset data. This establishes no reset semantics
    or storage ownership for writes. Unknown aliases are never masked.
    """
    normalized = list(images)
    aliases = []
    for index, image in enumerate(images):
        if not {_ARRAY, _TELEMETRY} <= image.records.keys():
            continue
        owner, telemetry = image.records[_ARRAY], image.records[_TELEMETRY]
        at, size, maximum = _span(raw, image, _ARRAY)
        target, length, capacity = _span(raw, image, _TELEMETRY)
        reset_at = at + maximum
        if owner.reset_data is None or max(reset_at, target) >= min(reset_at + size, target + length):
            continue
        if (index != 0 or (owner.attr, size, maximum) != (192, 13, 13)
                or (telemetry.attr, length, capacity) != (64, 4, 4)
                or target != reset_at + 3):
            raise ValueError('Unreviewed telemetry alias layout')
        overlaps = []
        for key, prop in image.records.items():
            start, count, limit = _span(raw, image, key)
            spans = [('data', start)]
            if prop.reset_data is not None:
                spans.append(('reset', start + limit))
            for kind, begin in spans:
                if max(begin, target) < min(begin + count, target + length):
                    overlaps.append((key, kind))
        if set(overlaps) != {(_ARRAY, 'reset'), (_TELEMETRY, 'data')}:
            raise ValueError('Additional scoped telemetry aliases')
        records = dict(image.records)
        records[_ARRAY] = replace(owner, reset_data=owner.reset_data[:3] + bytes(4) + owner.reset_data[7:])
        normalized[index] = replace(image, records=records)
        aliases.append({'image_index': index, 'property_id': f'{_ARRAY:08x}',
                        'reset_offset': reset_at, 'excluded_offset': target, 'excluded_bytes': 4})
    return normalized, aliases


def inspect(raw):
    images = bk4._snapshot_scope(raw)
    if not all(image.records for image in images):
        raise ValueError('Both positional images require scoped fields')
    normalized, aliases = _normalize_alias(raw, images)
    digests = _scope_images(normalized)
    for alias in aliases:
        index = alias['image_index']
        # Bind both normalization mode and exact positions across snapshots;
        # shifting pointers or adding/removing the alias must change the hash.
        digests[index] = hashlib.sha256(b'a7c2-readonly-telemetry-alias/1\0'
            + bytes.fromhex(digests[index])
            + struct.pack('<III', index, alias['reset_offset'], alias['excluded_offset'])).hexdigest()
    return {'schema': 'a7c2-readonly-settings-scope/2',
            'positional_sha256': digests, 'telemetry_aliases': aliases,
            'images': [bk4.image_summary(image) for image in images],
            'full_settings_parsed': False, 'chip_roles_verified': False,
            'write_ranges_verified': False}
