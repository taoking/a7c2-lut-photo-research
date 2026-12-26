"""Own BK4 images and SDK only; no camera, real backup or ARM execution."""
from array import array
from copy import deepcopy
from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lutphoto import bk4, slotsettings as q, slotio, runtimeobserve, workerinvoke
from lutphoto.captureprobe import _ProbePort, J1_SERVICE_PROFILE
from lutphoto.capturestore import Budget, Store, encoded
from research.tests import test_runtimeobserve as obs, test_workerinvoke as old
from research.tests.test_array_reset import packed, checksum


def snapshot(full):
    images = []
    for chip in ('AP', 'CP'):
        # Keep enough unreferenced allocation for the historical identity-only
        # reset-length projection, alongside the strict one-element decoder.
        raw = bytearray(packed(full[chip])[0]) + bytes(16)
        struct.pack_into('<I', raw, 28, struct.unpack_from('<I', raw, 28)[0] + 16)
        images.append(checksum(raw))
    return b'OWN CONTAINER' + b''.join(images) + b'OWN TAIL'


def fixture(phase='forward', changes=3):
    full = obs.binding.maps(); prop = bk4.Property
    full['AP'][0x003e000c] = prop(1, b'\x0c', None, 1)
    full['AP'][0x00e70003] = prop(2, b'\x01\x02\x03\x04', None, 4)
    full['AP'][0x02770015] = prop(0, b'X', None, 1)
    full['AP'][0x02cf0b6e] = prop(64, bytes(4), bytes(4), 4)
    for i in range(8):
        full['AP'][0x02cf0201 + i * 8] = prop(0, struct.pack('<I', i + 10), None, 4)
        full['AP'][0x02cf0300 + i] = prop(2, struct.pack('<I', i + 10 + (i < changes)), None, 4)
    full['CP'].update({key: prop(2, b'CP-OWN', None, 6) for key in q.s.c.devicesettings.PROTECTED})
    source = {'ram': deepcopy(full), 'saved': deepcopy(full)}
    fields = []
    for key in [0x02cf0cd0] + [0x02cf0201 + i * 8 for i in range(8)]:
        target = b'\0' if key == 0x02cf0cd0 else full['AP'][0x02cf0300 + (key - 0x02cf0201) // 8].data
        fields.append({'key': key, 'before_ram': full['AP'][key].data.hex(),
                       'before_saved': full['AP'][key].data.hex(), 'after': target.hex()})
    target = q.s._transition(source, fields)
    action = q.s._actions(fields, reverse=phase != 'forward')
    before, after = (source, target) if phase == 'forward' else (target, source)
    chips = {row['key']: 'AP' for row in fields}
    chips.update({0x02cf0300 + i: 'AP' for i in range(8)}); chips[0x02cf0cd1] = 'AP'
    chips.update({key: 'CP' for key in q.s.c.devicesettings.PROTECTED})
    properties = {key: len(full[chip][key].data) for key, chip in chips.items()}
    data = {name: (b'OWN-' + name.encode()) * 2 for name in (*q.w.NAMES, *q.s.c.RESOURCE_FILES)}
    files = {name: {'bytes': len(raw), 'sha256': q.w.sha(raw)} for name, raw in data.items()}
    binding = json.loads(obs.artifact().binding)
    identity = q.captureidentity.from_snapshot(snapshot(full), model='ILCE-7CM2')
    plan = q._Plan(phase, 1, binding, action['units'], properties, chips, files,
                   {state: len(snapshot(before[state])) for state in before}, before, after, identity,
                   action['save_required'], 'target' if phase == 'reverse' else 'source')
    artifacts = []
    for i in (1, 2):
        art = obs.artifact(); contract = art.check()
        contract.update(program_state=plan.program_state, AP_bytes=files['appFw.so']['bytes'],
                        AP_sha256=files['appFw.so']['sha256'], CP_sha256=files['cpapp-b.bin']['sha256'], nonce=f'{i:02x}' * 32)
        raw = art.blob + bytes([i]); build = json.loads(art.build)
        build.update(sha256=q.w.sha(raw), bytes=len(raw), contract_sha256=q.w.sha(encoded(contract)))
        artifacts.append(replace(art, blob=raw, contract=encoded(contract), build=encoded(build)))
    return plan, data, tuple(artifacts)


class Memory:
    def __init__(self, plan, data):
        self.plan, self.maps, self.data = plan, deepcopy(plan.before), data.copy()
        self.trace = []; self.unknown = self.stopped = self.enabled = False
    def snapshot(self, state): self.trace.append(('snapshot', state)); return snapshot(self.maps[state])
    def property(self, key): self.trace.append(('property', key)); return self.maps['ram'][self.plan.property_chips[key]][key].data
    def file(self, name): self.trace.append(('file', name)); raw = self.data[name]; return {'bytes': len(raw), 'sha256': q.w.sha(raw)}
    def enable_mutations(self): self.enabled = True
    def write(self, key, raw):
        assert self.enabled
        self.trace.append(('write', key)); self.maps['ram']['AP'][key] = replace(self.maps['ram']['AP'][key], data=raw)
    def save(self):
        assert self.enabled
        self.trace.append(('save',))
        self.maps['saved']['AP'].update({key: value for key, value in self.maps['ram']['AP'].items() if key >> 16 == 0x02cf})
    def observe(self, artifact, label):
        self.trace.append(('observe', label))
        return {'report': runtimeobserve.parse_reports(*obs.reports(artifact), artifact.check())}
    def stop(self, unknown=False): self.stopped = True; self.unknown |= unknown


class _Case(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='a7c2-settings-test-'); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve(); self.count = 0
    def store(self):
        self.count += 1; store = Store(self.root / str(self.count), events_limit=1024)
        self.addCleanup(store.close); return store
    def run_case(self, plan=None, io=None, artifacts=None, store=None):
        default, data, built = fixture()
        plan = default if plan is None else plan
        io = Memory(plan, data) if io is None else io
        return q._execute(io, plan, store or self.store(), plan.identity, artifacts or built)


class SettingsPhaseTests(_Case):
    def test_forward_and_both_known_reverse_stages_preserve_unselected_and_do_not_claim_restore(self):
        for phase in q.PHASES:
            plan, data, arts = fixture(phase); io = Memory(plan, data)
            result = self.run_case(plan, io, arts)
            self.assertTrue(result['settings_phase_checked']); self.assertEqual(io.maps, plan.after)
            self.assertEqual(len([e for e in io.trace if e[0] == 'file']), 140)
            self.assertEqual(len([e for e in io.trace if e[0] == 'snapshot']), 10)
            self.assertEqual(io.trace.count(('save',)), 1)
            self.assertEqual(len([e for e in io.trace if e[0] == 'write']), 3)
            self.assertFalse(result['restore_verified']); self.assertFalse(result['outer_authorization_verified'])
            self.assertFalse(result['physical_role_origin_verified']); self.assertEqual(plan.request_bound, 512)

    def test_noop_keeps_readbacks_and_observations_without_writes_or_save(self):
        plan, data, arts = fixture(changes=0); io = Memory(plan, data)
        self.run_case(plan, io, arts)
        self.assertFalse(any(e[0] in ('write', 'save') for e in io.trace))
        self.assertEqual(plan.request_bound, 505)

    def test_wrong_complete_program_or_resource_and_property_api_fail_before_observer(self):
        for fault in ('appFw.so', 'cpapp-b.bin', next(iter(q.s.c.RESOURCE_FILES)), 'api'):
            plan, data, arts = fixture(); io = Memory(plan, data)
            if fault == 'api': io.property = lambda key: b'WRONG'
            else: io.data[fault] += b'X'
            with self.assertRaises(q.SettingsStopped) as caught: self.run_case(plan, io, arts)
            self.assertFalse(caught.exception.facts['settings_write_attempted'])
            self.assertFalse(any(e[0] in ('observe', 'save', 'write') for e in io.trace))

    def test_ambiguous_roles_wrong_identity_and_non_st_stop_before_any_write(self):
        for fault in ('ambiguous', 'identity', 'non-ST', 'unsaved'):
            plan, data, arts = fixture(); io = Memory(plan, data)
            if fault == 'ambiguous':
                both = {**io.maps['ram']['AP'], **io.maps['ram']['CP']}
                for state in io.maps: io.maps[state] = {'AP': both.copy(), 'CP': both.copy()}
                plan = replace(plan, snapshot_sizes={state: len(snapshot(io.maps[state])) for state in io.maps})
            else:
                key = {'identity': 0x00e70003, 'non-ST': 0x02cf0cd0, 'unsaved': 0x02cf0cd2}[fault]
                old = io.maps['ram']['AP'][key]
                io.maps['ram']['AP'][key] = replace(old, data=b'\x09' * len(old.data))
            with self.assertRaises(q.SettingsStopped): self.run_case(plan, io, arts)
            self.assertFalse(any(e[0] in ('write', 'save', 'observe') for e in io.trace))

    def test_failed_write_or_save_is_attempted_once_and_never_retried_or_reversed(self):
        for operation in ('write', 'save'):
            plan, data, arts = fixture(); io = Memory(plan, data); original = getattr(io, operation)
            def fail(*args): original(*args); raise TimeoutError('own unknown result')
            setattr(io, operation, fail)
            with self.assertRaises(q.SettingsStopped) as caught: self.run_case(plan, io, arts)
            self.assertTrue(caught.exception.facts['protocol_outcome_unknown']); self.assertTrue(io.unknown)
            self.assertEqual(io.trace[-1][0], operation)
            self.assertEqual(len([e for e in io.trace if e[0] == operation]), 1)

    def test_other_field_changes_before_save_prevent_save_including_arrays_cp_and_outside_group(self):
        for chip, key in (('AP', 0x02cf0cd1), ('AP', 0x02cf0cd2), ('AP', 0x02770015), ('CP', 0x02a40000)):
            plan, data, arts = fixture(); io = Memory(plan, data); original = io.write
            def corrupt(unit, raw):
                original(unit, raw); value = io.maps['ram'][chip][key]
                io.maps['ram'][chip][key] = replace(value, data=b'Z' * len(value.data))
            io.write = corrupt
            with self.assertRaises(q.SettingsStopped): self.run_case(plan, io, arts)
            self.assertNotIn(('save',), io.trace)

    def test_save_without_persistence_and_observer_or_final_file_change_prevent_success(self):
        for fault in ('no-persistence', 'native', 'file', 'around-observer'):
            plan, data, arts = fixture(); io = Memory(plan, data)
            if fault == 'no-persistence': io.save = lambda: io.trace.append(('save',))
            else:
                original = io.observe
                def corrupt(art, label):
                    result = original(art, label)
                    if label == 'observe-after':
                        if fault == 'native': result['report']['bases'][2] = 77
                        elif fault == 'file': io.data['appFw.so'] += b'bad'
                        else: io.maps['saved']['AP'][0x02770015] = replace(io.maps['saved']['AP'][0x02770015], data=b'Y')
                    return result
                io.observe = corrupt
            store = self.store()
            with self.assertRaises(q.SettingsStopped): self.run_case(plan, io, arts, store)
            self.assertFalse((store.path / 'result.private.json').exists()); self.assertTrue(io.unknown)

    def test_durable_intent_failure_prevents_next_mutation(self):
        for name in ('SETTINGS_WRITE_INTENT', 'SETTINGS_SAVE_INTENT'):
            plan, data, arts = fixture(); io = Memory(plan, data); store = self.store(); event = store.event
            def fail(event_name, **kwargs):
                if event_name == name: raise OSError('own fsync failure')
                return event(event_name, **kwargs)
            with patch.object(store, 'event', side_effect=fail), self.assertRaises(q.SettingsStopped):
                self.run_case(plan, io, arts, store)
            self.assertNotIn(('save',), io.trace)
            if name == 'SETTINGS_WRITE_INTENT': self.assertFalse(any(e[0] == 'write' for e in io.trace))

    def test_reused_or_wrong_phase_observers_fail_before_any_io(self):
        plan, data, arts = fixture()
        for wrong in ((arts[0], arts[0]), fixture('reverse')[2]):
            io = Memory(plan, data)
            with self.assertRaises(q.SettingsStopped): self.run_case(plan, io, wrong)
            self.assertFalse(io.trace)

    def test_existing_telemetry_value_only_exception_does_not_allow_metadata_change(self):
        plan, data, arts = fixture(); io = Memory(plan, data); original = io.snapshot
        def changed(state):
            value = io.maps[state]['AP'][0x02cf0b6e]
            io.maps[state]['AP'][0x02cf0b6e] = replace(value, data=struct.pack('<I', len(io.trace)))
            return original(state)
        io.snapshot = changed
        self.assertTrue(self.run_case(plan, io, arts)['settings_phase_checked'])
        expected = deepcopy(plan.before); actual = deepcopy(expected)
        actual['ram']['AP'][0x02cf0b6e] = replace(actual['ram']['AP'][0x02cf0b6e], max_size=8)
        with self.assertRaises(ValueError): q._compare(expected, actual, complete=True)


class OwnedSettingsTests(_Case):
    def make_port(self, plan, data, arts, keep_trigger=False):
        memory = Memory(plan, data); pending = []; selected = [None]; temp_files = {}; packets = []
        with patch.object(old.q.w, 'load_sources', return_value=({}, old.SOURCES)), patch.object(
                old.q.wire.programidentity, '_load_policy', return_value=SimpleNamespace(sources=[SimpleNamespace(kind='stock', ap_bytes=4096, cp_bytes=8192)])):
            channel = old.q.wire.OfflineChannel('own', budget=Budget(512 * 1024 * 1024))
        device = object()
        def write(handle, ep, raw, timeout):
            assert handle is device and ep == 4
            packets.append(raw); length, pfunc, seq, *flags = struct.unpack('<IHH4B', raw[:12])
            assert length == len(raw) - 12 and pfunc == 0x40 and flags == [0]*4
            family, command = struct.unpack('<HH', raw[12:16]); payload = raw[16:]
            if family == 0x603:
                if command == 5: body = memory.snapshot('ram' if payload == b'\x01' else 'saved')
                elif command == 1: body = memory.property(struct.unpack('<I', payload)[0])
                elif command == 2: memory.enabled = True; memory.write(struct.unpack_from('<I', payload)[0], payload[4:]); body = b''
                elif command == 3: assert payload == b'\xcf\x02'; memory.enabled = True; memory.save(); body = b''
                else: raise AssertionError('Unexpected setting command')
            else:
                assert family == 0x1001; status = 0; body = b''
                if command == 15: selected[0] = payload[1:-1].decode().rsplit('/', 1)[-1]
                elif command == 17:
                    value = data.get(selected[0], temp_files.get(selected[0]))
                    if value is None: status = 0x10000006
                    else: body = value
                elif command == 16:
                    temp_files[selected[0]] = payload[3:]
                    if selected[0] == 'libJit.so':
                        art, = (a for a in arts if a.blob == payload[3:])
                        temp_files['a7c2.runtime.result'], temp_files['a7c2.probe.result'] = obs.reports(art)
                        if not keep_trigger:del temp_files['libJit.so']
                elif command == 18: del temp_files[selected[0]]
                else: raise AssertionError('Unexpected file command')
                body = struct.pack('<I', status) + body
            pending.append(struct.pack('<IHH4B', len(body), 0x40, seq, 3, 0, 0, 0))
            for i in range(0, len(body), 32768): pending.append(body[i:i+32768])
            return len(raw)
        def read(handle, ep, maximum, timeout):
            assert handle is device and ep == 0x83
            raw = pending.pop(0); assert len(raw) <= maximum
            return array('B', raw)
        host = SimpleNamespace(budget=channel.budget, blocked=False, check=channel.budget.check,
                               ops=SimpleNamespace(write=write, read=read, descriptor=lambda _: J1_SERVICE_PROFILE))
        owner = SimpleNamespace(key=SimpleNamespace(pid=0x0336), host=host, device=device, profile=J1_SERVICE_PROFILE,
                                incoming=0x83, outgoing=4, closed=False, unknown=False, transition=False, claimed=True)
        port = _ProbePort(owner, channel, {}); port.started = port.authenticated = True
        return port, memory, packets, pending, temp_files

    def test_owned_sdk_complete_phase_uses_same_handle_exact_packets_and_counts(self):
        plan, data, arts = fixture(); port, memory, packets, pending, temp_files = self.make_port(plan, data, arts)
        store = self.store(); deadline = port.channel.budget.deadline; limit = port.channel.wire_limit
        with patch.object(q.w, 'load_sources', return_value=({}, old.SOURCES)):
            io = slotio._OwnedIO(port, plan, store, 'own')
            result = q._execute(io, plan, store, plan.identity, arts)
        self.assertTrue(result['settings_phase_checked']); self.assertEqual(memory.maps, plan.after)
        self.assertEqual(len(packets), 508); self.assertLessEqual(len(packets), plan.request_bound)
        self.assertEqual(port.channel.calls, len(packets))
        self.assertEqual(port.channel.budget.deadline, deadline); self.assertEqual(port.channel.wire_limit, limit)
        self.assertFalse(pending); self.assertFalse(temp_files)
        self.assertEqual(len(list((store.path / 'evidence').glob('read-*.bin'))), 228)

    def test_entry_claim_is_once_only_and_remaining_count_or_bytes_block_before_io(self):
        plan, data, arts = fixture()
        @contextmanager
        def bundle(*args): yield (None, None, None, plan.binding)
        for fault in ('requests', 'payload', 'replay', 'success'):
            port, memory, packets, pending, files = self.make_port(plan, data, arts)
            port.channel = workerinvoke._Channel(port.channel, arts[0], 0, old.SOURCES)
            if fault == 'requests': port.channel.calls = 1
            elif fault == 'payload': port.channel.budget.used = port.channel.budget.limit - 1
            elif fault == 'replay': port._settings_phases = {(q.w.sha(encoded(plan.binding)), plan.phase)}
            output = self.root / ('entry-' + fault)
            with patch.object(q.s.b, '_open_bundle', bundle), patch.object(q, '_plan', return_value=plan), patch.object(q.w, 'load_sources', return_value=({}, old.SOURCES)):
                if fault == 'success':
                    self.assertTrue(q._run_on_port(port, 'own', 'own', output, phase=plan.phase,
                        expected_identity=plan.identity, observers=arts)['settings_phase_checked'])
                    count = len(packets)
                    with self.assertRaisesRegex(ValueError, 'already claimed'):
                        q._run_on_port(port, 'own', 'own', self.root/'repeat', phase=plan.phase,
                            expected_identity=plan.identity, observers=arts)
                    self.assertEqual(count, len(packets))
                else:
                    with self.assertRaises(ValueError): q._run_on_port(port, 'own', 'own', output, phase=plan.phase,
                        expected_identity=plan.identity, observers=arts)
                    self.assertFalse(packets); self.assertFalse(output.exists())

    def test_retained_observer_trigger_cleanup_fits_conservative_count(self):
        plan,data,arts=fixture();port,_,packets,_,_=self.make_port(plan,data,arts,keep_trigger=True)
        store=self.store()
        with patch.object(q.w,'load_sources',return_value=({},old.SOURCES)):
            io=slotio._OwnedIO(port,plan,store,'own')
            self.assertTrue(q._execute(io,plan,store,plan.identity,arts)['settings_phase_checked'])
        self.assertEqual(len(packets),512);self.assertEqual(len(packets),plan.request_bound)

    def test_write_save_reply_profile_rejects_status_prefix_and_nonzero_response(self):
        plan, data, arts = fixture(); port, *_ = self.make_port(plan, data, arts)
        for name in ('save', 'write:02cf0201'):
            for response, size in ((1, 0), (0, 4)):
                channel = slotio._Channel(port.channel, plan.units, plan.properties, plan.files, plan.snapshot_sizes)
                channel.mutations_enabled = True; channel.begin(name)
                with self.assertRaises(ValueError):
                    channel.feed(struct.pack('<IHH4B', size, 0x40, 1, 3, response, 0, 0))
                self.assertTrue(channel.blocked)

    def test_outer_store_close_failure_blocks_even_after_verified_settings(self):
        plan, data, arts = fixture(); port, *_ = self.make_port(plan, data, arts)
        output = self.root/'close-failure'
        @contextmanager
        def bundle(*args): yield (None, None, None, plan.binding)
        close = Store.close
        def failed_close(store):
            close(store)
            if store.path == output: raise OSError('own close failure')
        with patch.object(q.s.b, '_open_bundle', bundle), patch.object(q, '_plan', return_value=plan), patch.object(q.w, 'load_sources', return_value=({}, old.SOURCES)), patch.object(Store, 'close', failed_close):
            with self.assertRaises(OSError): q._run_on_port(port, 'own', 'own', output, phase=plan.phase,
                expected_identity=plan.identity, observers=arts)
        self.assertTrue(port.channel.blocked); self.assertTrue(port.unknown)

    def test_observer_local_wire_cap_does_not_shrink_later_complete_file_reads(self):
        plan, data, arts = fixture(); port, *_ = self.make_port(plan, data, arts)
        prior = port.channel; prior.wire_bytes = 12345
        observed = workerinvoke._Channel(prior, arts[0], 0, old.SOURCES)
        self.assertEqual(observed.wire_limit, prior.wire_limit)
        with self.assertRaises(ValueError): observed._check(8 * 1024 * 1024 + 1)
        next_channel = slotio._Channel(observed, plan.units, plan.properties, plan.files, plan.snapshot_sizes)
        next_channel._check(20 * 1024 * 1024)
        self.assertEqual(next_channel.budget, prior.budget); self.assertEqual(next_channel.wire_bytes, 12345)

    def test_channel_cannot_write_before_preflight_or_write_nonselected_units(self):
        plan, data, arts = fixture(); port, *_ = self.make_port(plan, data, arts)
        for name in ('save', 'write:02cf0201', 'write:02cf0cd1', 'write:02a40000'):
            channel = slotio._Channel(port.channel, plan.units, plan.properties, plan.files, plan.snapshot_sizes)
            with self.assertRaises(ValueError): channel.begin(name)
            self.assertTrue(channel.blocked)

    def test_snapshot_and_property_response_bounds_have_no_fake_status_word(self):
        plan, data, arts = fixture(); port, *_ = self.make_port(plan, data, arts)
        channel = slotio._Channel(port.channel, plan.units, plan.properties, plan.files, plan.snapshot_sizes)
        self.assertEqual(channel.requests['save'].data, b'\x03\x06\x03\x00\xcf\x02')
        self.assertFalse(channel.requests['property:02cf0cd0'].status_prefix)
        self.assertEqual(channel.requests['ram'].exact, plan.snapshot_sizes['ram'])


if __name__ == '__main__': unittest.main()
