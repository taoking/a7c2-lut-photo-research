"""Invocation failure tests and real owned-port calls on a self-made SDK only."""
from array import array
from dataclasses import replace
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lutphoto import workerinvoke as q, workerbuild as build
from lutphoto.capturestore import Budget, Store, encoded
from lutphoto.captureprobe import _ProbePort, J1_SERVICE_PROFILE


GUARDS = ('a7c2-preview-staged.so', 'a7c2.install.request', 'a7c2.install.result',
          'a7c2.names.request', 'a7c2.names.result', 'a7c2.probe.result', 'a7c2.runtime.result',
          'a7c2.wbi.request', 'a7c2.wbi.result', 'libJit.so', 'lut-names-staged.so',
          'lut-program-staged.so', 'lut-runtime-staged.so')
SOURCES = {'src/fl23/core.py': ('NATIVE_PATHS=' + repr(GUARDS)).encode(),
           'src/looks/looktool/devicesession.py': b'TEMP_NAMES=[]'}


def artifact(kind='program'):
    contract = ({'schema': 'a7c2-table-worker-contract/1', 'sizes': dict(zip(q.w.NAMES, (4096, 8192))),
                 'before': dict(zip(q.w.NAMES, ('11' * 32, '22' * 32))),
                 'after': dict(zip(q.w.NAMES, ('33' * 32, '44' * 32))), 'window_writes': 2}
                if kind == 'program' else {'schema': 'a7c2-offline-names-worker-contract/1',
                    'count': 68, 'AP': '11' * 32, 'target_AP': '33' * 32})
    blob = b'OWN-NONEXECUTABLE-TEST-FIXTURE' * 100
    return build._Built(kind, blob, encoded(contract),
        encoded({'bundle_manifest_sha256': '55' * 32, 'target_review_sha256': '66' * 32}),
        encoded({'sha256': q.w.sha(blob), 'bytes': len(blob), 'compile_time_ABI_assertions_passed': True,
                 'target_code_executed': False}))


def report(art, mode):
    c = json.loads(art.contract)
    if art.kind == 'program':
        return (struct.pack('<8s4I7q4Q', b'A7IRP001', 1, mode, 9, 0 if mode == 0 else 2,
                            0, 0, 0, 0, 0, 0, 17, 21, 22, 4096, 8192)
                + b''.join(bytes.fromhex(c['after' if mode == 2 else 'before'][n]) for n in q.w.NAMES)
                + (bytes(64) if mode == 0 else b''.join(bytes.fromhex(c['before' if mode == 2 else 'after'][n]) for n in q.w.NAMES)))
    counts = ((0, 0, 0, 0, 0), (68, 68, 68, 0, 0), (0, 0, 0, 68, 0), (0, 0, 0, 0, 68))[mode]
    return struct.pack('<8s4I7q6I32s', b'A7NMR001', 1, mode, 9, 68,
                       0, 0, 0, 0, 0, 0, 17, *counts, 0, bytes.fromhex(c['target_AP' if mode == 3 else 'AP']))


class MemoryFiles:
    def __init__(self, art, mode):
        self.art, self.mode = art, mode
        self.files, self.trace = {}, []
        self.unknown = self.stopped = False
        self.channel = SimpleNamespace(guard_names=GUARDS + ('ld.so.preload',))

    def read(self, name):
        self.trace.append(('read', name))
        return self.files.get(name)

    def write(self, name, raw):
        self.trace.append(('write', name))
        self.files[name] = raw
        if name == 'libJit.so':
            self.files[q.PATHS[self.art.kind][2]] = report(self.art, self.mode)

    def remove(self, name):
        self.trace.append(('remove', name))
        self.files.pop(name)

    def stop(self, unknown=False):
        self.stopped = True
        self.unknown |= unknown


class WorkerInvocationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='a7c2-invoke-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.count = 0

    def store(self):
        self.count += 1
        store = Store(self.root / str(self.count))
        self.addCleanup(store.close)
        return store

    def run_case(self, art=None, mode=1, transport=None, store=None):
        art = art or artifact()
        store = store or self.store()
        transport = transport or MemoryFiles(art, mode)
        return q._invoke(transport, art, mode, store), transport, store

    def test_all_program_and_name_modes_stage_report_and_cleanup_with_durable_intents(self):
        for kind in ('program', 'names'):
            for mode in range(3 if kind == 'program' else 4):
                art = artifact(kind)
                result, io, store = self.run_case(art, mode)
                self.assertTrue(result['cleanup_verified'])
                self.assertFalse(result['full_readback_verified'])
                self.assertFalse(result['installation_complete'])
                self.assertFalse(result['restore_verified'])
                self.assertFalse(io.files)
                self.assertEqual(io.trace.count(('write', 'libJit.so')), 1)
                self.assertEqual([name for action, name in io.trace if action == 'remove'][-1], q.PATHS[kind][2])
                events = [json.loads(p.read_bytes())['event'] for p in sorted((store.path / 'events').glob('*.json'))]
                self.assertLess(events.index('TRIGGER_INTENT'), events.index('REPORT_VERIFIED'))
                self.assertLess(events.index('REPORT_VERIFIED'), events.index('TEMP_REMOVE_INTENT'))
                self.assertEqual((store.path / 'evidence/native-report.bin').read_bytes(), report(art, mode))

    def test_any_existing_guard_including_empty_preload_blocks_upload(self):
        for name in GUARDS + ('ld.so.preload',):
            io = MemoryFiles(artifact(), 1); io.files[name] = b''
            with self.assertRaises(q.InvocationStopped) as caught:
                self.run_case(transport=io)
            self.assertFalse(caught.exception.facts['trigger_attempted'])
            self.assertFalse(any(row[0] in ('write', 'remove') for row in io.trace))
            self.assertEqual(io.files, {name: b''})

    def test_staged_byte_mismatch_stops_before_trigger_and_preserves_files(self):
        io = MemoryFiles(artifact(), 1)
        original = io.write
        def corrupt(name, raw):
            original(name, raw)
            io.files[name] += b'bad'
        io.write = corrupt
        with self.assertRaises(q.InvocationStopped) as caught:
            self.run_case(transport=io)
        self.assertFalse(caught.exception.facts['trigger_attempted'])
        self.assertFalse(any(x[0] == 'remove' for x in io.trace))
        self.assertTrue(io.files)

    def test_trigger_timeout_keyboardinterrupt_or_missing_report_is_unknown_no_cleanup(self):
        for failure in (TimeoutError(), KeyboardInterrupt(), 'missing'):
            io = MemoryFiles(artifact(), 1); original = io.write
            def trigger(name, raw):
                original(name, raw)
                if name == 'libJit.so':
                    if failure == 'missing': io.files.pop('a7c2.install.result')
                    else: raise failure
            io.write = trigger
            with self.assertRaises(q.InvocationStopped) as caught:
                self.run_case(transport=io)
            self.assertTrue(caught.exception.facts['protocol_outcome_unknown'])
            self.assertTrue(io.unknown)
            self.assertEqual(io.trace.count(('write', 'libJit.so')), 1)
            self.assertFalse(any(x[0] == 'remove' for x in io.trace))

    def test_failed_report_status_hash_or_length_prevents_all_cleanup(self):
        for offset in (16, 24, 112, 176, None):
            io = MemoryFiles(artifact(), 1); original = io.write
            def corrupt(name, raw):
                original(name, raw)
                if name == 'libJit.so':
                    value = bytearray(io.files['a7c2.install.result'])
                    if offset is None: value.append(0)
                    else: value[offset] ^= 1
                    io.files['a7c2.install.result'] = bytes(value)
            io.write = corrupt
            with self.assertRaises(q.InvocationStopped): self.run_case(transport=io)
            self.assertTrue(io.unknown)
            self.assertFalse(any(x[0] == 'remove' for x in io.trace))

    def test_journal_failure_before_stage_or_trigger_never_issues_next_write(self):
        real_event = Store.event
        for event in ('INVOCATION_PREFLIGHT', 'TEMP_WRITE_INTENT', 'TRIGGER_INTENT', 'REPORT_VERIFIED'):
            io = MemoryFiles(artifact(), 1)
            def fail(store, event_name, **kwargs):
                if event_name == event: raise OSError('own fsync failure')
                return real_event(store, event_name, **kwargs)
            with patch.object(Store, 'event', fail), self.assertRaises(q.InvocationStopped):
                self.run_case(transport=io)
            triggered = event == 'REPORT_VERIFIED'
            self.assertEqual(('write', 'libJit.so') in io.trace, triggered)
            self.assertEqual(io.unknown, triggered)
            self.assertFalse(any(x[0] == 'remove' for x in io.trace))

    def test_raw_report_storage_failure_is_unknown_without_cleanup(self):
        real_put = Store.put
        def fail(store, name, raw, **kwargs):
            if name == 'evidence/native-report.bin': raise OSError('own disk full')
            return real_put(store, name, raw, **kwargs)
        io = MemoryFiles(artifact(), 1)
        with patch.object(Store, 'put', fail), self.assertRaises(q.InvocationStopped):
            self.run_case(transport=io)
        self.assertTrue(io.unknown)
        self.assertFalse(any(x[0] == 'remove' for x in io.trace))

    def test_cleanup_content_change_is_preserved_and_no_further_io(self):
        io = MemoryFiles(artifact(), 1); original = io.read; seen = [0]
        def changed(name):
            if name == 'a7c2.install.result' and name in io.files:
                seen[0] += 1
                if seen[0] == 2: io.files[name] = b'FOREIGN'
            return original(name)
        io.read = changed
        with self.assertRaises(q.InvocationStopped) as caught: self.run_case(transport=io)
        self.assertTrue(caught.exception.facts['report_verified'])
        self.assertEqual(io.files['a7c2.install.result'], b'FOREIGN')
        self.assertFalse(any(x[0] == 'remove' for x in io.trace))
        self.assertEqual(io.trace[-1], ('read', 'a7c2.install.result'))

    def test_cleanup_failure_or_unconfirmed_delete_stops_immediately(self):
        for failure in (True, False):
            io = MemoryFiles(artifact(), 1)
            def remove(name):
                io.trace.append(('remove', name))
                if failure: raise TimeoutError('own unlink timeout')
            io.remove = remove
            with self.assertRaises(q.InvocationStopped): self.run_case(transport=io)
            self.assertEqual([x for x in io.trace if x[0] == 'remove'], [('remove', 'libJit.so')])
            self.assertEqual(io.files['a7c2.install.result'], report(io.art, io.mode))
            self.assertTrue(io.stopped)

    def test_every_cleanup_conflict_preserves_all_files_before_first_delete(self):
        for selected in ('libJit.so', 'lut-program-staged.so', 'a7c2.install.request', 'a7c2.install.result'):
            io = MemoryFiles(artifact(), 1); original = io.read
            def changed(name):
                # The report read is complete when cleanup starts at libJit.
                if name == 'libJit.so' and 'a7c2.install.result' in io.files:
                    io.files[selected] = b'FOREIGN'
                return original(name)
            io.read = changed
            with self.subTest(selected=selected), self.assertRaises(q.InvocationStopped):
                self.run_case(transport=io)
            self.assertFalse(any(action == 'remove' for action, _ in io.trace))
            self.assertEqual(io.files[selected], b'FOREIGN')

    def test_late_change_is_rechecked_and_preserves_report_without_retrigger(self):
        io = MemoryFiles(artifact(), 1); original = io.remove
        def changed(name):
            original(name)
            if name == 'libJit.so': io.files['a7c2.install.request'] = b'FOREIGN'
        io.remove = changed
        with self.assertRaises(q.InvocationStopped): self.run_case(transport=io)
        self.assertEqual(io.files['a7c2.install.request'], b'FOREIGN')
        self.assertEqual(io.files['a7c2.install.result'], report(io.art, io.mode))
        self.assertEqual(io.trace.count(('write', 'libJit.so')), 1)
        self.assertEqual(io.trace[-1], ('read', 'a7c2.install.request'))

    def test_host_report_corruption_stops_before_any_camera_deletion(self):
        io = MemoryFiles(artifact(), 1); store = self.store(); original = io.read
        def changed(name):
            if name == 'libJit.so' and 'a7c2.install.result' in io.files:
                (store.path/'evidence/native-report.bin').write_bytes(b'CORRUPT')
            return original(name)
        io.read = changed
        with self.assertRaises(q.InvocationStopped): self.run_case(transport=io, store=store)
        self.assertFalse(any(action == 'remove' for action, _ in io.trace))
        self.assertEqual(io.files['a7c2.install.result'], report(io.art, io.mode))

    def prior(self):
        policy = SimpleNamespace(sources=[SimpleNamespace(kind='stock', ap_bytes=4096, cp_bytes=8192)])
        with patch.object(q.w, 'load_sources', return_value=({}, SOURCES)), patch.object(q.wire.programidentity, '_load_policy', return_value=policy):
            return q.wire.OfflineChannel('own', budget=Budget(8 * 1024 * 1024))

    def test_packets_limits_absence_empty_and_no_read_capability_escape(self):
        channel = q._Channel(self.prior(), artifact(), 1, SOURCES)
        self.assertNotIn('ram', channel.requests)
        self.assertNotIn('write:a7c2.install.result', channel.requests)
        self.assertNotIn('remove:ld.so.preload', channel.requests)
        with self.assertRaises(ValueError): channel.begin('write:libJit.so')
        for status, data, expected in ((0x10000006, b'', True), (0, b'', False), (0, b'test', False)):
            channel = q._Channel(self.prior(), artifact(), 1, SOURCES)
            channel.selected = 'libJit.so'
            sink = q.Sink(65536, budget=channel.budget)
            channel.begin('read:libJit.so', sink)
            channel.feed(struct.pack('<IHH4B', 4 + len(data), 0x40, 1, 3, 0, 0, 0))
            channel.feed(struct.pack('<I', status) + data)
            self.assertEqual(channel.result['missing'], expected)
            self.assertFalse(channel.blocked)
        channel = q._Channel(self.prior(), artifact(), 1, SOURCES)
        channel.selected = 'libJit.so'
        packet = channel.begin('write:libJit.so')
        self.assertEqual(packet[12:], b'\x01\x10\x10\0\0\xff\0' + artifact().blob)

    def test_framing_bad_status_partial_response_wrong_sequence_and_deadline_stop(self):
        for issue in ('status', 'partial', 'sequence', 'version', 'reply-data', 'deadline'):
            prior = self.prior(); prior.sequence = 7; prior.calls = 341
            channel = q._Channel(prior, artifact(), 1, SOURCES); channel.selected = 'libJit.so'
            channel.begin('write:libJit.so')
            self.assertEqual(channel.calls, 342)
            with self.assertRaises((ValueError, TimeoutError)):
                if issue == 'deadline': channel.budget.deadline = 0
                channel.feed(struct.pack('<IHH4B', 5 if issue == 'reply-data' else 4, 0x40,
                                          8 if issue == 'sequence' else 7, 2 if issue == 'version' else 3, 0, 0, 0))
                if issue == 'partial': channel.feed(b'too much')
                else: channel.feed(struct.pack('<I', 1 if issue == 'status' else 0) + (b'x' if issue == 'reply-data' else b''))
            self.assertTrue(channel.blocked)

    def test_real_owned_port_sdk_calls_use_same_handle_endpoints_and_no_replay(self):
        art = artifact(); memory = MemoryFiles(art, 1); pending = []; packets = []
        prior = self.prior(); prior.sequence = 73; prior.calls = 30
        device = object(); selected = [None]
        def write(handle, ep, raw, timeout):
            self.assertIs(handle, device); self.assertEqual(ep, 4)
            packets.append(raw)
            size, function, seq, *flags = struct.unpack('<IHH4B', raw[:12])
            self.assertEqual(size, len(raw) - 12); self.assertEqual((function, flags), (0x40, [0, 0, 0, 0]))
            family, command = struct.unpack('<HH', raw[12:16]); self.assertEqual(family, 0x1001)
            data, status, payload = raw[16:], 0, b''
            if command == 15:
                path = data[1:-1].decode(); selected[0] = path.rsplit('/', 1)[-1]
            elif command == 17:
                value = memory.read(selected[0]); status = 0x10000006 if value is None else 0
                payload = b'' if value is None else value
            elif command == 16: memory.write(selected[0], data[3:])
            elif command == 18: memory.remove(selected[0])
            else: self.fail('Unexpected SDK command')
            body = struct.pack('<I', status) + payload
            pending.extend((struct.pack('<IHH4B', len(body), 0x40, seq, 3, 0, 0, 0), body))
            return len(raw)
        def read(handle, ep, maximum, timeout):
            self.assertIs(handle, device); self.assertEqual(ep, 0x83)
            raw = pending.pop(0); self.assertLessEqual(len(raw), maximum)
            return array('B', raw)
        ops = SimpleNamespace(write=write, read=read, descriptor=lambda _: J1_SERVICE_PROFILE)
        host = SimpleNamespace(budget=prior.budget, blocked=False, check=prior.budget.check, ops=ops)
        owner = SimpleNamespace(key=SimpleNamespace(pid=0x0336), host=host, device=device,
            profile=J1_SERVICE_PROFILE, incoming=0x83, outgoing=4, closed=False, unknown=False, transition=False, claimed=True)
        port = _ProbePort(owner, prior, {})
        port.started = port.authenticated = True
        store = self.store()
        with patch.object(q.w, 'load_sources', return_value=({}, SOURCES)):
            transport = q._OwnedTransport(port, art, 1, store, 'own')
            result = q._invoke(transport, art, 1, store)
            self.assertTrue(result['cleanup_verified'])
            self.assertEqual(struct.unpack('<IHH4B', packets[0][:12])[2], 73)
            self.assertEqual(port.channel.calls, 30 + len(packets))
            with self.assertRaisesRegex(ValueError, 'already claimed'):
                q._OwnedTransport(port, art, 1, store, 'own')
        self.assertFalse(memory.files)
        self.assertFalse(pending)

    def test_artifact_change_invalid_mode_and_unowned_transport_rejected_before_io(self):
        for art, mode in ((replace(artifact(), blob=b'BAD'), 1), (artifact(), True), (artifact(), 3)):
            io = MemoryFiles(artifact(), 1)
            with self.assertRaises(ValueError): self.run_case(art, mode, io)
            self.assertFalse(io.trace)
        with self.assertRaises(ValueError): q._OwnedTransport(object(), artifact(), 1, self.store(), 'missing')

    def test_import_and_builder_help_do_not_import_usb_or_compiler(self):
        code = "import sys;from lutphoto import workerinvoke,workerbuild;assert not any(n.split('.')[0] in ('usb','macfl23','pmca','elftools','ziglang') for n in sys.modules);workerbuild.main(['--help'])"
        result = subprocess.run([sys.executable, '-S', '-B', '-c', code], capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__': unittest.main()
