"""Restricted existing-session properties, snapshots and complete file reads.

QAQLeonard v2.1 / ma1co Senser command shapes. No discovery, authentication,
arbitrary writes, global backup restore or new camera CLI. Settings execution
and user authorization belong to the reviewed outer coordinator.
"""
import struct
from types import MappingProxyType

from . import bk4, captureprotocol as wire, workercontracts as w, workerinvoke
from .capturestore import Sink, Store


class _Channel(wire.OfflineChannel):
    def __init__(self, previous, fields, properties, files, snapshot_sizes):
        if (not isinstance(previous, wire.OfflineChannel) or previous.active or previous.blocked
                or previous.unknown or previous.exit_claimed):
            raise ValueError('Healthy idle shared channel required')
        self.__dict__.update(previous.__dict__)
        if set(snapshot_sizes) != {'ram', 'saved'} or any(type(n) is not int or not 0 < n <= bk4.MAX_SNAPSHOT for n in snapshot_sizes.values()):
            raise ValueError('Exact frozen snapshot sizes required for this narrow phase')
        requests = {state: wire._Request(0x40, struct.pack('<HHB', 0x603, 5, memory),
                     snapshot_sizes[state], snapshot_sizes[state])
                    for state, memory in (('ram', 1), ('saved', 0))}
        # AP/CP plus exactly the known 68 resource paths, bound by the caller.
        if set(files) != set(w.NAMES) | set(w.customcontracts.RESOURCE_FILES):
            raise ValueError('Exactly the complete fixed file inventory required')
        for name, info in files.items():
            path = {'appFw.so': 'usr/lib/appFw.so', 'cpapp-b.bin': 'cp/cpapp-b.bin'}.get(name, 'usr/share/app/' + name)
            requests['select:' + name] = wire._Request(0x40, struct.pack('<HHB', 0x1001, 15, 0)
                                                       + b'/tmp/jiritsu/../../' + path.encode('ascii') + b'\0', 0, 0, True)
            requests['read:' + name] = wire._Request(0x40, b'\x01\x10\x11\0\0\xff\0', info['bytes'], info['bytes'], True)
        for key, size in properties.items():
            if type(key) is not int or not 0 <= key <= 0xffffffff or type(size) is not int or not 1 <= size <= 64:
                raise ValueError('Bounded exact property reads required')
            requests[f'property:{key:08x}'] = wire._Request(0x40, struct.pack('<HHI', 0x603, 1, key), size, size)
        if len(fields) != 9 or len({row['key'] for row in fields}) != 9:
            raise ValueError('Nine selected descriptor units required')
        self.writes = {}
        for row in fields:
            raw = bytes.fromhex(row['target']); key = row['key']
            if key >> 16 != 0x02cf or key == 0x02cf0b6e or len(raw) not in (1, 4) or properties.get(key) != len(raw):
                raise ValueError('Selected unit shape differs')
            if row['write_required']:
                self.writes[key] = raw
                requests[f'write:{key:08x}'] = wire._Request(0x40, struct.pack('<HHI', 0x603, 2, key) + raw, 0, 0)
        requests['save'] = wire._Request(0x40, struct.pack('<HHH', 0x603, 3, 0x02cf), 0, 0)
        self.requests = MappingProxyType(requests); self.selected = None
        self.guard_names = (); self.mutations_enabled = False

    def _header_version_allowed(self, version):
        return version in (0, 3) and self.last_header[6] == 0

    def begin(self, name, sink=None):
        if (name == 'save' or name.startswith('write:')) and not self.mutations_enabled:
            self.blocked = True
            raise ValueError('Settings stage checks not complete')
        return super().begin(name, sink)


class _OwnedIO:
    def __init__(self, port, plan, store, archive):
        from .captureprobe import _ProbePort, J1_SERVICE_PROFILE
        if (type(port) is not _ProbePort or port.owner.profile != J1_SERVICE_PROFILE or port.pid != 0x0336
                or not port.authenticated or not port.started or port.stopped or port.unknown or type(store) is not Store):
            raise ValueError('Existing authenticated J1-owned port required')
        port._ready(); store.check()
        w.load_sources(archive, inventory=w.ROOT / 'research/upstream-backup-loader.lock.json')
        self.port, self.plan, self.store, self.archive = port, plan, store, archive
        self._attach()

    def _attach(self):
        self.port.channel = _Channel(self.port.channel, self.plan.units, self.plan.properties, self.plan.files, self.plan.snapshot_sizes)

    @property
    def unknown(self):
        return self.port.unknown or self.port.owner.unknown or self.port.channel.unknown

    def stop(self, unknown=False):
        self.port.channel.blocked = True
        if unknown:
            self.port.channel._poison(); self.port.unknown = self.port.owner.unknown = True

    def _receive(self, name, *, contents):
        self.store.event('SLOT_READ_INTENT', operation=name)
        if name.startswith('read:'):
            self.port.exchange('select:' + name[5:], None)
        spec = self.port.channel.requests[name]
        relative = f'evidence/read-{self.port.channel.calls:04d}.bin'
        sink = Sink(spec.limit, exact=spec.exact, budget=self.port.channel.budget, store=self.store, relative=relative)
        try:
            response = self.port.exchange(name, sink); info = response['payload']
            self.store.verify(relative, info); self.store.documents[relative] = info
            self.store.event('SLOT_READ_COMPLETE', operation=name, file=relative, payload=info)
            return self.store.read(relative, info) if contents else info
        finally:
            sink.close()

    def property(self, key): return self._receive(f'property:{key:08x}', contents=True)
    def snapshot(self, state): return self._receive(state, contents=True)
    def file(self, name): return self._receive('read:' + name, contents=False)

    def enable_mutations(self): self.port.channel.mutations_enabled = True

    def write(self, key, raw):
        if self.port.channel.writes.get(key) != raw:
            raise ValueError('Write differs from bound selected unit')
        self.port.exchange(f'write:{key:08x}', None)

    def save(self): self.port.exchange('save', None)

    def observe(self, artifact, label):
        result = workerinvoke._invoke_on_port(self.port, artifact, 0, self.store.path / label, self.archive)
        if not result['report']['runtime_already_ST']:
            raise ValueError('Native base is outside the already-ST trial scope')
        self._attach()
        return result
