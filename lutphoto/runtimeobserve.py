"""Build and check a bounded AP observer; no discovery, setters or device CLI.

QAQLeonard fixed v3.0.3 probe/layout, with a local read-only observer. All native
execution still requires the future outer session/identity/authorization gate.
"""
import json
import os
from pathlib import Path
import re
import secrets
import struct
import subprocess
import tempfile

from . import runtimebinding as r, settingsplan, workerbuild, workercontracts as w
from .capturestore import Store, encoded

SOURCE = Path(__file__).parent / 'native/runtime_observe.c'
HEADER = struct.Struct('<8sIIqIIqqQ32s4I')
REPORT_BYTES = 248
PROBE = struct.Struct('<8sII4qQ4I')
PROBE_LIMIT = 72 + 524288 + 32768 + 256


def _contract(contract):
    if contract['schema'] != 'a7c2-runtime-observer/1':
        raise ValueError('Observer contract required')
    key, index = r._selected(contract['slot'])
    if (contract['key'], contract['index'], contract['target'], contract['report_bytes']) != (key, index, 0, REPORT_BYTES):
        raise ValueError('Observer slot or report ABI differs')
    for name in ('nonce', 'AP_sha256', 'CP_sha256', 'header_sha256', 'observer_source_sha256', 'probe_source_sha256'):
        w.hash_bytes(contract[name])
    if contract['nonce'] == '00' * 32 or contract['native_state_writes'] is not False:
        raise ValueError('Bound read-only observation required')
    return contract


def _compile(header, sources, native, *, extra_sources=None, extra_assertions='', model_assertions=True):
    r.verify_sources(sources)
    command = w.customhost.compiler_command('zig')
    if command is None:
        raise ValueError('Audited Zig 0.13.0 environment required')
    unit = '#include "observer.c"\n'
    assertions = ''
    for name, offset in (('magic', 0), ('version', 8), ('slot', 12), ('status', 16), ('model', 24),
                         ('reserved', 28), ('pid', 32), ('euid', 40), ('base', 48), ('nonce', 56),
                         ('current_before', 88), ('current_after', 92), ('guards_checked', 96),
                         ('reserved2', 100), ('before', 104), ('after', 176)):
        assertions += f'_Static_assert(__builtin_offsetof(struct Observation,{name})=={offset},"{name}");\n'
    assertions += '_Static_assert(sizeof(struct Report)==72,"probe ABI");\n'
    assertions += '_Static_assert(sizeof(observation_nonce)==32,"nonce size");\n'
    assertions += '_Static_assert(sizeof(guards)/sizeof(guards[0])==12 && sizeof(targets)/sizeof(targets[0])==1,"counts");\n'
    unit += (assertions if model_assertions else '') + extra_assertions
    with tempfile.TemporaryDirectory(prefix='a7c2-observer-') as temp:
        folder = Path(temp)
        for name, data in (('probe.c', sources['src/fl23/native/probe.c']), ('observer.c', native),
                           ('manifest.h', header), ('assertions.c', unit.encode())):
            (folder / name).write_bytes(data)
        for name, data in (extra_sources or {}).items():
            if name not in ('model.c', 'ranges.h') or type(data) is not bytes:
                raise ValueError('Only local model/range compile inputs accepted')
            (folder / name).write_bytes(data)
        env = os.environ.copy()
        env['ZIG_GLOBAL_CACHE_DIR'] = str(folder / 'global-cache'); env['ZIG_LOCAL_CACHE_DIR'] = str(folder / 'local-cache')
        flags = ['cc', '-target', 'aarch64-linux-gnu', '-shared', '-fPIC', '-O2', '-ffreestanding',
                 '-fno-builtin', '-fno-stack-protector', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
                 '-nostdlib', '-g0', '-Wl,--strip-debug', '-Wl,--no-undefined', '-Wl,-Bsymbolic', '-Wl,-z,noexecstack',
                 '-I', str(folder), '-DPATCH_MANIFEST="manifest.h"', '-o', str(folder / 'observer.elf'), str(folder / 'assertions.c')]
        result = subprocess.run(command + flags, env=env, capture_output=True, timeout=60)
        if result.returncode:
            raise ValueError('Observer ABI compilation failed; diagnostics omitted')
        raw = w.customcontracts.bounded_read(folder / 'observer.elf', 65536)
        report = {**w.customhost.inspect_elf(raw, shared=True), **w.inspect_loads(raw),
                  'compile_time_ABI_assertions_passed': True, 'target_code_executed': False,
                  'observer_source_sha256': w.sha(native), 'probe_source_sha256': w.sha(sources['src/fl23/native/probe.c']),
                  'manifest_header_sha256': w.sha(header)}
    return report, raw


def build(archive, bundle, directory, sources, *, program_state='source'):
    """Offline build from a verified bundle and exact seven-source inventory."""
    if type(program_state) is not str or program_state not in ('source', 'target'):
        raise ValueError('Explicit source or derived-target observation required')
    source, output = Path(bundle).absolute(), Path(directory).absolute()
    if source != source.resolve(strict=True) or output == source or source in output.parents or output in source.parents:
        raise ValueError('Canonical source and separate new build directory required')
    r.verify_sources(sources)
    store = Store(directory)
    try:
        store.require_space(4 * 1024 * 1024)
        with settingsplan.b._open_bundle(archive, bundle) as (policy, inputs, review, binding):
            slot = review.report['selected_slot']
            header, contract = r._metadata(policy, inputs.ap, slot, sources)
            stock = next(row for row in policy.sources if row.kind == 'stock')
            if len(inputs.cp) != stock.cp_bytes or w.sha(inputs.cp) != stock.cp_sha:
                raise ValueError('Complete original CP required before observation')
            expected_ap, expected_cp = inputs.ap, inputs.cp
            if program_state == 'target':
                expected_ap, expected_cp = review.programs['AP'], review.programs['CP']
                # Derive from the same verified bundle; do not accept a new AP
                # identity or substitute guards to accommodate modified code.
                for offset, code in w.literal(sources[r.PYTHON_SOURCE], 'SIGNATURES').items():
                    raw = bytes.fromhex(code)
                    if expected_ap[offset:offset + len(raw)] != raw:
                        raise ValueError('Derived target changes an observer guard')
                descriptor = settingsplan.b.p._descriptor_bindings
                if descriptor(expected_ap, [slot], policy) != descriptor(inputs.ap, [slot], policy):
                    raise ValueError('Derived target changes observer descriptors')
            nonce = secrets.token_bytes(32)
            if nonce == bytes(32):
                raise ValueError('Nonzero observation nonce required')
            header += (f'static const u32 observation_slot={slot};\n'
                       f'static const u8 observation_nonce[]={w.cbytes(nonce)};\n').encode('ascii')
            native = SOURCE.read_bytes()
            contract.update(schema='a7c2-runtime-observer/1', nonce=nonce.hex(), CP_sha256=w.sha(expected_cp),
                            AP_sha256=w.sha(expected_ap), AP_bytes=len(expected_ap), program_state=program_state,
                            header_sha256=w.sha(header), observer_source_sha256=w.sha(native),
                            probe_source_sha256=w.sha(sources['src/fl23/native/probe.c']), report_bytes=REPORT_BYTES,
                            read_only_preflight_available=True, native_state_writes=False)
            _contract(contract)
            store.event('OBSERVER_COMPILE_INTENT', binding=binding, nonce=nonce.hex())
            report, raw = _compile(header, sources, native)
            report.update(contract_sha256=w.sha(encoded(contract)), binding_sha256=w.sha(encoded(binding)))
            artifact = workerbuild._Built('observe', raw, encoded(contract), encoded(binding), encoded(report))
            artifact.check()
            store.put('source/observer.elf', raw, limit=65536)
            store.put('evidence/observer-contract.json', artifact.contract)
            result = {'schema': 'a7c2-private-observer-build/1', **binding, 'contract': contract, 'build': report,
                      'phase': 'OBSERVER_BUILT_OFFLINE', 'device_operations_enabled': False,
                      'native_execution_verified': False, 'program_write_authorized': False}
        for name, info in tuple(store.documents.items()): store.verify(name, info)
        store.put('build.private.json', encoded(result)); store.event('OBSERVER_BUILD_COMPLETE')
    finally:
        store.close()
    return result, artifact


def parse_reports(raw, probe, contract):
    """Validate exact observer + original probe reports, preserving non-ST facts."""
    _contract(contract)
    if type(raw) is not bytes or len(raw) != REPORT_BYTES or type(probe) is not bytes or not PROBE.size < len(probe) < PROBE_LIMIT:
        raise ValueError('Bounded observer and probe bytes required')
    (magic, version, slot, status, model, reserved, pid, euid, base, nonce,
     current, after_current, guards, reserved2) = HEADER.unpack_from(raw)
    if ((magic, version, slot, status, model, reserved, euid, nonce, guards, reserved2) !=
            (b'A7OBS001', 1, contract['slot'], 0, 16, 0, 0, bytes.fromhex(contract['nonce']), 12, 0)
            or pid <= 0 or not 0 < base <= 0xffffffffffff or base & 4095):
        raise ValueError('Observer header or build nonce differs')
    before = list(struct.unpack_from('<18I', raw, 104)); after = list(struct.unpack_from('<18I', raw, 176))
    if not 0 <= current < 18 or current != after_current or before != after or before[contract['index']] > 11:
        raise ValueError('Unstable or invalid runtime observation')
    pmagic, pv, pm, ps, peuid, ppid, cleanup, pbase, maps_len, mounts_len, cmd_len, pres = PROBE.unpack_from(probe)
    if ((pmagic, pv, pm, ps, peuid, ppid, cleanup, pbase, pres) !=
            (b'A7PRB001', 1, 16, 0, 0, pid, 0, base, 0)
            or not 0 < maps_len < 524288 or not 0 < mounts_len < 32768 or not 0 < cmd_len < 256
            or len(probe) != PROBE.size + maps_len + mounts_len + cmd_len):
        raise ValueError('Probe identity, cleanup or extent differs')
    maps = probe[72:72 + maps_len]; mounts = probe[72 + maps_len:72 + maps_len + mounts_len]
    cmd = probe[-cmd_len:]
    if not maps.endswith(b'\n') or not mounts.endswith(b'\n') or not cmd.endswith(b'\0') or not cmd.split(b'\0', 1)[0]:
        raise ValueError('Empty command line or truncated probe text')
    mappings = []
    for line in maps.splitlines():
        match = re.fullmatch(rb'([0-9a-f]+)-([0-9a-f]+) (r[-w][-x][ps]) ([0-9a-f]+) [0-9a-f]+:[0-9a-f]+ [0-9]+\s+(/\S+)', line)
        if match and match[5] == b'/usr/lib/appFw.so' and int(match[4], 16) == 0:
            mappings.append((int(match[1], 16), int(match[2], 16)))
    if len(mappings) != 1 or mappings[0][0] != base or mappings[0][1] <= base:
        raise ValueError('Unique expected AP mapping required')
    return {'schema': 'a7c2-runtime-observation/1', 'slot': slot, 'current': current, 'bases': before,
            'pid': pid, 'base': base, 'nonce': nonce.hex(), 'runtime_already_ST': before[contract['index']] == 0,
            'stable_double_read': True, 'report_sha256': w.sha(raw), 'probe_sha256': w.sha(probe),
            'cmdline_sha256': w.sha(cmd),
            'observation_origin_verified': False, 'full_source_readback_verified': False,
            'settings_preservation_verified': False, 'program_write_authorized': False, 'restore_verified': False}


def check_eligibility(raw, probe, contract, before, after):
    """Offline scope check around an observation, not a write authorization.

    Require already-ST RAM/saved/model and exact companion preservation. The
    executor must independently prove freshness, same body, property roles and
    full current source files; passing caller-provided maps cannot prove those.
    """
    result = parse_reports(raw, probe, contract)
    if set(before) != {'ram', 'saved'} or set(after) != {'ram', 'saved'}:
        raise ValueError('Separate RAM and saved observations required')
    arrays = {state: r.array_transition(before[state], after[state], contract['slot']) for state in ('ram', 'saved')}
    if not result['runtime_already_ST'] or any(row['changed_indices'] for row in arrays.values()):
        raise ValueError('First-trial already-ST and unchanged-array scope not satisfied')
    result.update(already_ST_scope_checked_offline=True, arrays=arrays)
    return result
