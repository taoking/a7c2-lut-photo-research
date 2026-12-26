"""Own observer/probe packets and C syscall harness; no device or target execution."""
from array import array
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lutphoto import runtimeobserve as q, workerinvoke as invoke, workerbuild
from lutphoto.capturestore import Store, encoded
from lutphoto.captureprobe import _ProbePort, J1_SERVICE_PROFILE
from research.tests import test_runtimebinding as binding, test_workerinvoke as previous


def artifact(slot=1):
    contract = {'schema': 'a7c2-runtime-observer/1', 'slot': slot, 'index': slot + 9,
                'key': 0x02cf0cd0 + 2 * (slot - 1), 'target': 0, 'report_bytes': 248,
                'nonce': 'ab' * 32, 'AP_sha256': '11' * 32, 'CP_sha256': '22' * 32,
                'header_sha256': '33' * 32, 'observer_source_sha256': '44' * 32,
                'probe_source_sha256': '55' * 32, 'native_state_writes': False}
    bind = {'bundle_manifest_sha256': '66' * 32, 'target_review_sha256': '77' * 32}
    raw = b'OWN-NONEXECUTABLE-OBSERVER'
    build = {'sha256': q.w.sha(raw), 'bytes': len(raw), 'compile_time_ABI_assertions_passed': True,
             'target_code_executed': False, 'contract_sha256': q.w.sha(encoded(contract)),
             'binding_sha256': q.w.sha(encoded(bind)), 'manifest_header_sha256': contract['header_sha256'],
             **{key: contract[key] for key in ('observer_source_sha256', 'probe_source_sha256')}}
    return workerbuild._Built('observe', raw, encoded(contract), encoded(bind), encoded(build))


def reports(art, value=0):
    contract = art.check(); values = list(range(10)) + [0] * 8; values[contract['index']] = value
    raw = struct.pack('<8sIIqIIqqQ32s4I36I', b'A7OBS001', 1, contract['slot'], 0, 16, 0,
                      123, 0, 0x10000000, bytes.fromhex(contract['nonce']), 10, 10, 12, 0, *values, *values)
    maps = b'10000000-1a000000 r-xp 00000000 00:01 12 /usr/lib/appFw.so\n'
    mounts = b'/dev/root / ext4 ro 0 0\n'; cmd = b'own-fixture-app\0'
    probe = struct.pack('<8sII4qQ4I', b'A7PRB001', 1, 16, 0, 0, 123, 0, 0x10000000,
                        len(maps), len(mounts), len(cmd), 0) + maps + mounts + cmd
    return raw, probe


class Memory(previous.MemoryFiles):
    def __init__(self, art, value=0):
        super().__init__(art, 0); self.value = value

    def write(self, name, raw):
        self.trace.append(('write', name)); self.files[name] = raw
        if name == 'libJit.so':
            self.files['a7c2.runtime.result'], self.files['a7c2.probe.result'] = reports(self.art, self.value)
            del self.files[name]  # Original probe unlinks the trigger.


class ObserverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='a7c2-observe-test-'); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve(); self.count = 0

    def store(self):
        self.count += 1; store = Store(self.root / str(self.count)); self.addCleanup(store.close); return store

    def test_st_and_non_st_all_slots_preserve_observations_without_authorizing_writes(self):
        for slot in range(1, 7):
            for value in (0, 7, 11):
                art = artifact(slot); result = q.parse_reports(*reports(art, value), art.check())
                self.assertEqual(result['runtime_already_ST'], value == 0)
                self.assertEqual(result['bases'][slot + 9], value)
                for key in ('observation_origin_verified', 'program_write_authorized', 'restore_verified'):
                    self.assertFalse(result[key])

    def test_main_header_nonce_stability_and_reserved_fields_are_strict(self):
        art = artifact(); raw, probe = reports(art)
        for at, fmt, value in ((0, '<8s', b'A7LBS001'), (8, '<I', 2), (12, '<I', 2), (16, '<q', -5),
                               (24, '<I', 15), (28, '<I', 1), (32, '<q', 0), (40, '<q', 1),
                               (48, '<Q', 0), (56, '<32s', bytes(32)), (88, '<I', 18),
                               (92, '<I', 9), (96, '<I', 11), (100, '<I', 1), (176, '<I', 9)):
            bad = bytearray(raw); struct.pack_into(fmt, bad, at, value)
            with self.subTest(at=at), self.assertRaises(ValueError): q.parse_reports(bytes(bad), probe, art.check())
        for bad in (raw[:-1], raw + b'x', bytearray(raw)):
            with self.assertRaises(ValueError): q.parse_reports(bad, probe, art.check())

    def test_probe_identity_cleanup_and_extents_must_match_main(self):
        art = artifact(); raw, probe = reports(art)
        for at, fmt, value in ((0, '<8s', b'A7OBS001'), (8, '<I', 2), (12, '<I', 15), (16, '<q', -5),
                               (24, '<q', 1), (32, '<q', 124), (40, '<q', -2), (48, '<Q', 0x20000000),
                               (56, '<I', 0), (60, '<I', 32768), (64, '<I', 256), (68, '<I', 1)):
            bad = bytearray(probe); struct.pack_into(fmt, bad, at, value)
            with self.subTest(at=at), self.assertRaises(ValueError): q.parse_reports(raw, bytes(bad), art.check())
        for bad in (probe[:-1], probe + b'x', probe.replace(b'/usr/lib/appFw.so', b'/tmp/zzz/appFw.so')):
            with self.assertRaises(ValueError): q.parse_reports(raw, bad, art.check())

    def test_prewrite_eligibility_requires_both_st_views_and_unchanged_arrays(self):
        art = artifact(); before = {'ram': binding.maps(), 'saved': binding.maps()}
        result = q.check_eligibility(*reports(art), art.check(), before, deepcopy(before))
        self.assertTrue(result['already_ST_scope_checked_offline'])
        self.assertFalse(result['program_write_authorized'])
        with self.assertRaises(ValueError): q.check_eligibility(*reports(art, 7), art.check(), before, deepcopy(before))
        after = deepcopy(before); after['saved']['AP'][0x02cf0cd1] = replace(after['saved']['AP'][0x02cf0cd1], data=bytes(13))
        with self.assertRaises(ValueError): q.check_eligibility(*reports(art), art.check(), before, after)
        before['saved']['AP'][0x02cf0cd0] = replace(before['saved']['AP'][0x02cf0cd0], data=b'\x07')
        with self.assertRaises(ValueError): q.check_eligibility(*reports(art), art.check(), before, deepcopy(before))

    def test_observer_contract_binding_and_source_changes_rejected(self):
        art = artifact(); contract = art.check()
        for key, value in (('nonce', 'cd' * 32), ('observer_source_sha256', '99' * 32), ('native_state_writes', True)):
            with self.assertRaises(ValueError): replace(art, contract=encoded({**contract, key: value})).check()
        with self.assertRaises(ValueError): replace(art, binding=encoded({'bundle_manifest_sha256': '88' * 32, 'target_review_sha256': '77' * 32})).check()

    def test_two_reports_persist_before_cleanup_and_no_request_or_setter_upload(self):
        art = artifact(); memory = Memory(art); store = self.store()
        result = invoke._invoke(memory, art, 0, store)
        self.assertTrue(result['cleanup_verified']); self.assertFalse(memory.files)
        self.assertEqual([row for row in memory.trace if row[0] == 'write'], [('write', 'lut-runtime-staged.so'), ('write', 'libJit.so')])
        for name, raw in zip(('native-report', 'probe-report'), reports(art)):
            self.assertEqual((store.path / ('evidence/' + name + '.bin')).read_bytes(), raw)
        events = [json.loads(p.read_bytes())['event'] for p in sorted((store.path / 'events').glob('*.json'))]
        self.assertLess(events.index('REPORT_VERIFIED'), events.index('TEMP_REMOVE_INTENT'))

    def test_valid_non_st_observation_cleans_then_blocks_session(self):
        art = artifact(); memory = Memory(art, 7)
        result = invoke._invoke(memory, art, 0, self.store())
        self.assertTrue(memory.stopped); self.assertFalse(memory.unknown)
        self.assertTrue(result['first_trial_scope_rejected']); self.assertFalse(memory.files)

    def test_missing_or_mismatched_extra_report_stops_without_cleanup(self):
        for fault in ('missing', 'mismatch', 'partial', 'nonce'):
            art = artifact(); memory = Memory(art); original = memory.write
            def write(name, raw):
                original(name, raw)
                if name != 'libJit.so': return
                if fault == 'missing': del memory.files['a7c2.probe.result']
                elif fault == 'partial': memory.files['a7c2.probe.result'] = b'X'
                elif fault == 'nonce':
                    bad = bytearray(memory.files['a7c2.runtime.result']); bad[56] ^= 1
                    memory.files['a7c2.runtime.result'] = bytes(bad)
                else:
                    bad = bytearray(memory.files['a7c2.probe.result']); struct.pack_into('<q', bad, 32, 999)
                    memory.files['a7c2.probe.result'] = bytes(bad)
            memory.write = write
            with self.subTest(fault=fault), self.assertRaises(invoke.InvocationStopped) as error:
                invoke._invoke(memory, art, 0, self.store())
            self.assertTrue(error.exception.facts['protocol_outcome_unknown'])
            self.assertFalse(any(row[0] == 'remove' for row in memory.trace))

    def test_extra_save_failure_and_cleanup_content_change_preserve_evidence(self):
        art = artifact(); memory = Memory(art); store = self.store(); put = store.put
        def fail(name, *args, **kwargs):
            if name == 'evidence/probe-report.bin': raise OSError('own full disk')
            return put(name, *args, **kwargs)
        with patch.object(store, 'put', side_effect=fail), self.assertRaises(invoke.InvocationStopped):
            invoke._invoke(memory, art, 0, store)
        self.assertTrue(memory.unknown); self.assertFalse(any(x[0] == 'remove' for x in memory.trace))
        memory = Memory(art); read = memory.read; count = [0]
        def changed(name):
            if name == 'a7c2.probe.result':
                count[0] += 1
                if count[0] == 3: memory.files[name] = b'foreign'
            return read(name)
        memory.read = changed
        with self.assertRaises(invoke.InvocationStopped): invoke._invoke(memory, art, 0, self.store())
        self.assertEqual(memory.files['a7c2.probe.result'], b'foreign')

    def test_observer_channel_has_exact_existing_paths_and_no_request_or_program_upload(self):
        prior = previous.WorkerInvocationTests().prior(); art = artifact()
        channel = invoke._Channel(prior, art, 0, previous.SOURCES)
        self.assertEqual(set(channel.uploads), {'lut-runtime-staged.so', 'libJit.so'})
        self.assertEqual(channel.requests['read:a7c2.probe.result'].limit, q.PROBE_LIMIT)
        self.assertEqual({n for n in channel.requests if n.startswith('remove:')},
                         {'remove:' + n for n in ('lut-runtime-staged.so', 'libJit.so', 'a7c2.runtime.result', 'a7c2.probe.result')})
        for mode in (True, 1, 2):
            with self.assertRaises(ValueError): invoke._Channel(prior, art, mode, previous.SOURCES)

    def test_real_owned_port_saves_both_reports_on_same_sdk_handle_and_rejects_replay(self):
        art = artifact(); memory = Memory(art); pending = []; chosen = [None]; packets = []
        prior = previous.WorkerInvocationTests().prior(); prior.sequence = 73; prior.calls = 30
        device = object()
        def write(handle, ep, raw, timeout):
            self.assertIs(handle, device); self.assertEqual(ep, 4); packets.append(raw)
            size, function, seq, *flags = struct.unpack('<IHH4B', raw[:12])
            self.assertEqual(size, len(raw) - 12); self.assertEqual((function, flags), (0x40, [0, 0, 0, 0]))
            family, command = struct.unpack('<HH', raw[12:16]); self.assertEqual(family, 0x1001)
            data, status, payload = raw[16:], 0, b''
            if command == 15: chosen[0] = data[1:-1].decode().rsplit('/', 1)[-1]
            elif command == 17:
                value = memory.read(chosen[0]); status = 0x10000006 if value is None else 0; payload = b'' if value is None else value
            elif command == 16: memory.write(chosen[0], data[3:])
            elif command == 18: memory.remove(chosen[0])
            else: self.fail('unexpected command')
            body = struct.pack('<I', status) + payload
            pending.extend((struct.pack('<IHH4B', len(body), 0x40, seq, 3, 0, 0, 0), body)); return len(raw)
        def read(handle, ep, limit, timeout):
            self.assertIs(handle, device); self.assertEqual(ep, 0x83)
            raw = pending.pop(0); self.assertLessEqual(len(raw), limit); return array('B', raw)
        ops = SimpleNamespace(write=write, read=read, descriptor=lambda _: J1_SERVICE_PROFILE)
        host = SimpleNamespace(budget=prior.budget, blocked=False, check=prior.budget.check, ops=ops)
        owner = SimpleNamespace(key=SimpleNamespace(pid=0x0336), host=host, device=device, profile=J1_SERVICE_PROFILE,
                                incoming=0x83, outgoing=4, closed=False, unknown=False, transition=False, claimed=True)
        port = _ProbePort(owner, prior, {}); port.started = port.authenticated = True; store = self.store()
        with patch.object(q.w, 'load_sources', return_value=({}, previous.SOURCES)):
            transport = invoke._OwnedTransport(port, art, 0, store, 'own')
            result = invoke._invoke(transport, art, 0, store)
            self.assertTrue(result['cleanup_verified']); self.assertEqual(port.channel.calls, 30 + len(packets))
            with self.assertRaisesRegex(ValueError, 'already claimed'): invoke._OwnedTransport(port, art, 0, store, 'own')
        self.assertFalse(memory.files); self.assertFalse(pending)

    def test_import_does_not_load_usb_compiler_or_native_library(self):
        script = "import sys;from lutphoto import runtimeobserve;assert not any(n.split('.')[0] in ('usb','macfl23','pmca','elftools','ziglang','ctypes') for n in sys.modules)"
        process = subprocess.run([sys.executable, '-S', '-B', '-c', script], capture_output=True, timeout=15)
        self.assertEqual(process.returncode, 0, process.stderr)


if __name__ == '__main__': unittest.main()
