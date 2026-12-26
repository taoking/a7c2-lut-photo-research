"""Offline single-slot live-model contracts; no native loader or device access.

Derived from QAQLeonard v3.0.3 runtimebindings and look_bindings.c. The separate
source inventory and retained MIT notice are described in ACKNOWLEDGEMENTS.md.
These checks authenticate structure, never the origin of an observation.
"""
import hashlib
import json
from pathlib import Path
import struct

from . import workercontracts as w
from .bk4 import Property

COMMIT = '782785641ca9f8b984940c7274b48706219e0da4'
PIN = w.ROOT / 'research/upstream-runtime-binding.lock.json'
PYTHON_SOURCE = 'src/looks/looktool/runtimebindings.py'
SOURCE_MEMBERS = frozenset(('LICENSE', 'src/fl23/LICENSE', 'src/fl23/NOTICE.md', 'src/looks/LICENSE', PYTHON_SOURCE,
                          'src/looks/native/look_bindings.c', 'src/fl23/native/probe.c'))
REPORT = struct.Struct('<8sIIq6I18I18I')


def _selected(slot):
    if type(slot) is not int or not 1 <= slot <= 6:
        raise ValueError('One custom slot from 1 through 6 required')
    return 0x02cf0cd0 + 2 * (slot - 1), 9 + slot


def verify_sources(sources):
    """Verify source bytes without importing upstream Python or changing pins."""
    pin = json.loads(PIN.read_bytes())
    if (pin['schema'] != 'a7c2-runtime-binding-source-audit/1' or pin['commit'] != COMMIT
            or pin['camera_integration_enabled'] is not False
            or set(pin['files']) != SOURCE_MEMBERS or set(sources) != SOURCE_MEMBERS):
        raise ValueError('Runtime binding source inventory differs')
    for name, spec in pin['files'].items():
        raw = sources[name]
        if type(raw) is not bytes or not 0 < len(raw) == spec['bytes'] <= 100000:
            raise ValueError('Runtime binding source extent differs')
        blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        if w.sha(raw) != spec['sha256'] or blob != spec['git_blob_sha1']:
            raise ValueError('Runtime binding source fingerprint differs')
    return pin


def _metadata(policy, ap, slot, sources):
    """Bind ST metadata to the complete original AP, not signatures alone."""
    key, index = _selected(slot)
    pin = verify_sources(sources)
    stock = next(row for row in policy.sources if row.kind == 'stock')
    if type(ap) is not bytes or len(ap) != stock.ap_bytes or w.sha(ap) != stock.ap_sha:
        raise ValueError('Pinned complete original 2.01 AP required')
    row = struct.unpack_from('<8I', ap, policy.descriptors_at + index * 32)
    if row[:3] != (3, key, 0x10000) or row[6] != 0x14ea + index:
        raise ValueError('Selected runtime descriptor differs')
    signatures = w.literal(sources[PYTHON_SOURCE], 'SIGNATURES')
    if len(signatures) != 12:
        raise ValueError('Expected twelve fixed function signatures')
    lines = ['struct Guard {u64 offset;u32 length;const u8 *code;};',
             'struct Target {u32 index,value;};']
    guards = []
    for i, (offset, code) in enumerate(signatures.items()):
        raw = bytes.fromhex(code)
        if type(offset) is not int or not 0 <= offset < len(ap) or not 0 < len(raw) <= 128:
            raise ValueError('Invalid native signature extent')
        if ap[offset:offset + len(raw)] != raw:
            raise ValueError('Native menu function signature differs')
        lines.append(f'static const u8 code_{i}[]={w.cbytes(raw)};')
        guards.append(f'{{{offset}UL,{len(raw)},code_{i}}}')
    lines += ['static const struct Guard guards[]={' + ','.join(guards) + '};',
              'static const u32 guard_count=12;',
              f'static const struct Target targets[]={{{{{index},0}}}};',
              'static const u32 target_count=1;']
    header = ('\n'.join(lines) + '\n').encode('ascii')
    contract = {'schema': 'a7c2-single-slot-runtime-binding/1', 'commit': pin['commit'],
                'AP_bytes': len(ap), 'AP_sha256': w.sha(ap), 'slot': slot, 'key': key,
                'index': index, 'target': 0, 'header_sha256': w.sha(header),
                'report_bytes': REPORT.size, 'read_only_preflight_available': False,
                'native_module_has_no_request_mode': True, 'device_operations_enabled': False}
    return header, contract


def parse_report(raw, slot):
    """Check one ST target; preserve all other 17 values and current selection."""
    key, index = _selected(slot)
    if type(raw) is not bytes or len(raw) != REPORT.size:
        raise ValueError('Exactly 192 immutable report bytes required')
    magic, version, count, status, model, reserved, current, end, mask, reserved2, *values = REPORT.unpack(raw)
    if (magic, version, count, status, model, reserved, reserved2) != (b'A7LBS001', 1, 1, 0, 16, 0, 0):
        raise ValueError('Native single-slot report header differs')
    before, after = values[:18], values[18:]
    expected = before[:]; expected[index] = 0
    changed = (1 << index) if before[index] != 0 else 0
    if not 0 <= current < 18 or end != current or before[index] > 11 or after != expected or mask != changed:
        raise ValueError('Native single-slot transition or preservation differs')
    return {'slot': slot, 'key': key, 'index': index, 'target': 0,
            'before': before, 'after': after, 'current': current, 'changed_mask': mask,
            'report_sha256': w.sha(raw), 'report_structure_checked': True,
            'observation_origin_verified': False, 'restore_verified': False}


def array_transition(before, after, slot):
    """Compare complete decoded maps immediately around native ST synchronization.

    Nine recipe units must already match their prepared values. Only the one
    selected companion may change, and each changed byte must become ST (0).
    Saved and RAM views must be checked separately. No array setter is supplied.
    """
    key, _ = _selected(slot); companion = key + 1
    if set(before) != {'AP', 'CP'} or set(after) != {'AP', 'CP'}:
        raise ValueError('Both decoded AP and CP maps required')
    for chip in ('AP', 'CP'):
        if set(before[chip]) != set(after[chip]):
            raise ValueError('Decoded property inventory changed')
        for item, old in before[chip].items():
            new = after[chip][item]
            if type(old) is not Property or type(new) is not Property:
                raise ValueError('Strict decoded property metadata required')
            if (chip, item) != ('AP', companion) and old != new:
                raise ValueError('Unexpected property or metadata change')
    if key not in before['AP'] or companion not in before['AP']:
        raise ValueError('Selected base and companion must both exist')
    if before['AP'][key].data != b'\x00' or before['AP'][key].attr != 0x60:
        raise ValueError('Save selected base as ST before synchronization')
    old, new = before['AP'][companion], after['AP'][companion]
    if (old.attr != 0xc0 or new.attr != old.attr or len(old.data) != 13 or len(new.data) != 13
            or new.max_size != old.max_size or new.reset_data != old.reset_data):
        raise ValueError('Selected companion layout or metadata differs')
    changes = [i for i, (a, b) in enumerate(zip(old.data, new.data)) if a != b]
    if any(new.data[i] != 0 for i in changes):
        raise ValueError('Companion changed to a value other than ST')
    return {'key': companion, 'attr': old.attr, 'max_size': old.max_size,
            'reset': None if old.reset_data is None else old.reset_data.hex(),
            'before': old.data.hex(), 'after': new.data.hex(), 'changed_indices': changes,
            'array_write_enabled': False, 'exact_array_inverse_available': not changes}


def inspect_sync(raw, slot, before, after):
    """Join structural evidence; never grant program-write or recovery permission."""
    if set(before) != {'ram', 'saved'} or set(after) != {'ram', 'saved'}:
        raise ValueError('Separate RAM and saved observations required')
    result = parse_report(raw, slot)
    arrays = {state: array_transition(before[state], after[state], slot) for state in ('ram', 'saved')}
    result.update(schema='a7c2-offline-runtime-sync-observation/1', arrays=arrays,
                  original_model_already_ST=result['before'][result['index']] == 0,
                  exact_inverse_requires_additional_work=bool(result['changed_mask']) or
                      any(r['changed_indices'] for r in arrays.values()),
                  program_write_authorized=False, device_operations_enabled=False)
    return result
