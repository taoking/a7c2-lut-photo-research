"""Recheck existing J3 files with strict array-aware offline consumers.

No device access, target export, role promotion or old receipt modification.
Run from the repository with python -m research.review_j4_settings --help.
"""
import argparse
import json
import sys

from lutphoto import bk4, capturefullinspect, captureidentity, captureinspect
from lutphoto import capturescope, customcontracts as c, programidentity as p
from lutphoto import settingsbinding as s, slottarget
from lutphoto.captureevidence import _read_receipt

SCHEMA = 'a7c2-j4-settings-compatibility/1'
ROLES = {'AP': 0, 'CP': 1}  # Pinned source convention, never inferred by sorting.


def _decoded(state):
    return {chip: {f'{key:08x}': {'attr': prop.attr, 'data': prop.data.hex()}
                   for key, prop in records.items()} for chip, records in zip(('AP', 'CP'), state)}


def inspect(archive, directory, receipt):
    baseline = capturefullinspect.inspect(archive, directory, receipt)
    if baseline['classification'] != 'CONSISTENT_SERVICE_CAPTURE_RECORDS':
        raise ValueError('Completed J3 evidence required')
    value = _read_receipt(receipt)
    if value['schema'] != 'a7c2-service-capture-result/2' or value['phase'] != 'CAPTURE_COMPLETE':
        raise ValueError('Current completed receipt required')
    policy = p._load_policy(archive)
    reader = captureinspect._Reader(directory)
    def read(name):
        raw, info = reader.read(name, captureinspect.MATERIALS[name], content=True)
        if info != value['files'][name]: raise ValueError('Material fingerprint changed')
        return raw
    try:
        ap, cp = (read(name) for name in captureinspect.CORE[:2])
        identity = p._identify(ap, cp, policy)
        if identity['kind'] != 'stock': raise ValueError('Exact stock source required')
        bindings = p._descriptor_bindings(ap, list(range(1, 7)), policy)
        states, scopes, reports = [], [], []
        for name in captureinspect.CORE[2:]:
            raw = read(name)
            if captureidentity.from_snapshot(raw, model=value['observations']['usb_model']) != value['observations']['service_identity']:
                raise ValueError('Snapshot identity differs')
            if capturescope.inspect(raw) != value['snapshots'][name]:
                raise ValueError('Historical capture scope differs')
            state, scope, report = s._snapshot_bytes(raw, ROLES)
            # Roles remain explicit content assertions. Reject crossed fields;
            # do not turn positional correspondence into physical attestation.
            images = bk4.parse_snapshot(raw)
            if (set(c.devicesettings.PROTECTED) & images[0].records.keys()
                    or ({f.key for f in bindings.fields} | set(bindings.references)) & images[1].records.keys()):
                raise ValueError('Crossed positional role fields')
            states.append(state); scopes.append(scope)
            reports.append({'active_properties': [len(i.records) for i in images],
                'scoped_properties': [len(r) for r in state],
                'array_reset_properties': [sum(bool(v.attr & 0x80 and v.attr & 0x74) for v in i.records.values()) for i in images],
                'all_storage_disjoint': True, 'identity_rechecked': True,
                'historical_scope_unchanged': True, 'reset_decoding_profile': report['reset_decoding_profile']})
        checks = [s._check_values(bindings, states[0], state, scopes[0], scope)
                  for state, scope in zip(states[1:], scopes[1:])]
        # One unchanged selected value satisfies the identity-transition case;
        # no synthetic modification is represented as a captured after-state.
        key = bindings.fields[0].key
        capsule = {'schema': c.SETTINGS_SCHEMA, 'expected': {f'{key:08x}': states[0][0][key].data.hex()},
                   **{name: _decoded(state) for name, state in zip(bk4.FILES, states)}}
        encoded = json.dumps(capsule, sort_keys=True, separators=(',', ':')).encode()
        c.settings_contract(c.decode_json(encoded))
        inverse_cases = 0
        for slot in range(1, 7):
            selected = p._descriptor_bindings(ap, [slot], policy)
            # Exercise the actual downstream setting consumer in memory only.
            # ST is a test target, not a user-selected look or installation.
            _, _, result = slottarget._settings(selected, states[0], states[1], scopes[0], scopes[1])
            if not all(row['exact_scoped_inverse_verified'] for row in result['snapshots'].values()):
                raise ValueError('Scoped inverse failed')
            inverse_cases += 1
        reader.check()
        if _read_receipt(receipt) != value: raise ValueError('Original receipt changed')
    finally:
        reader.close()
    return {'schema': SCHEMA, 'validation_complete': True, 'device_operations': False,
            'material_fingerprints_rechecked': baseline['material_fingerprints_checked'],
            'exact_stock_programs_verified': True, 'descriptor_rows': len(bindings.fields) + len(bindings.references),
            'snapshot_checks': reports, 'four_state_values_resets_layout_checked': len(checks) == 3,
            'four_state_identity_contract_bytes': len(encoded), 'json_limit': c.MAX_JSON,
            'record_limit': c.MAX_RECORDS, 'single_slot_scoped_inverse_cases': inverse_cases,
            'role_basis': 'pinned-positional-contract-and-disjoint-content',
            'physical_chip_roles_independently_verified': False, 'targets_saved': False,
            'full_BK4_target_generated': False, 'write_or_restore_verified': False,
            'node_accepted': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('archive', 'directory', 'receipt'): parser.add_argument('--' + name, required=True)
    args = parser.parse_args(argv)
    try:
        result = inspect(args.archive, args.directory, args.receipt)
        print(json.dumps(result, sort_keys=True)); return 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, KeyboardInterrupt):
        print(json.dumps({'schema': SCHEMA, 'validation_complete': False, 'device_operations': False})); return 1


if __name__ == '__main__': sys.exit(main())
