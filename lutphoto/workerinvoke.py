"""Internal single-worker invocation on an already-owned J1 service port.

Derived from pinned QAQLeonard devicesession.invoke and ma1co Senser/Jiritsu
encoding. No discovery, authentication, CLI, whole-install or recovery entry.
The outer executor must establish current body/program identity, permissions,
stage order, backup, runtime-ST and full readback requirements before using it.
"""
import json
import struct
from types import MappingProxyType

from . import captureprotocol as wire, workercontracts as w, workerbuild
from .capturestore import Sink, Store, encoded

PATHS = MappingProxyType({
    'program': ('lut-program-staged.so', 'a7c2.install.request', 'a7c2.install.result', 240),
    'names': ('lut-names-staged.so', 'a7c2.names.request', 'a7c2.names.result', 136),
    'observe': ('lut-runtime-staged.so', None, 'a7c2.runtime.result', 248),
    'boot': ('lut-runtime-staged.so', None, 'a7c2.runtime.result', 368),
    'wbi': ('lut-program-staged.so', 'a7c2.wbi.request', 'a7c2.wbi.result', 192),
})


def request_bound(kind):
    """Four owned files; include pre-cleanup reads and retained libJit.

    Fourteen guards require 28 framed requests. Each of the four cleanup
    files needs select/read, select/remove, select/read, plus an earlier
    select/read before any deletion. The local payload cap remains 8 MiB.
    """
    if kind not in PATHS:
        raise ValueError('Known worker kind required')
    return 28 + (10 if kind in ('observe', 'boot') else 12) + 4 * 8


def _request(artifact, mode):
    if artifact.kind=='wbi':
        if type(mode) is not int or mode not in (0,1):raise ValueError('Fixed WBI mode required')
        return struct.pack('<8sII',b'A7WBI001',mode,0)
    if artifact.kind not in ('observe','boot'):
        return w.request(artifact.kind, mode)
    if type(mode) is not int or mode != 0:
        raise ValueError('Observer has no write or synchronization mode')
    return None


class InvocationStopped(RuntimeError):
    def __init__(self, facts):
        super().__init__('Worker invocation stopped; preserve evidence, no replay')
        self.facts = facts


class _Channel(wire.OfflineChannel):
    """Same framing and session counters, restricted to one compiled invocation.

    File reads allow explicit missing (status 0x10000006 with no data), while
    writes/deletes require successful, empty replies. A present empty file is
    distinct from absence. Version 0/3 here is reviewed but hardware untested.
    """
    def __init__(self, previous, artifact, mode, sources):
        if (not isinstance(previous, wire.OfflineChannel) or previous.active or previous.blocked
                or previous.unknown or previous.exit_claimed):
            raise ValueError('Healthy idle framed channel required')
        if type(artifact) is not workerbuild._Built:
            raise TypeError('Builder-produced worker required')
        artifact.check()
        request = _request(artifact, mode)
        self.__dict__.update(previous.__dict__)
        stage, req, result, report_bytes = PATHS[artifact.kind]
        guards = wire._guard_paths(sources)
        paths = {name[6:]: path for name, path in guards}
        owned = {stage, result, 'libJit.so'} | ({req} if req else set())
        if artifact.kind in ('observe','boot'): owned.add('a7c2.probe.result')
        if not owned | {'ld.so.preload'} <= paths.keys():
            raise ValueError('Pinned temporary inventory differs')
        self.guard_names = tuple(paths)
        self.artifact, self.mode = artifact, mode
        self.uploads = {stage: artifact.blob, 'libJit.so': artifact.blob}
        if req: self.uploads[req] = request
        limits = {stage: 65536, result: report_bytes, 'libJit.so': 65536}
        if req: limits[req] = 16
        if artifact.kind in ('observe','boot'):
            from .runtimeobserve import PROBE_LIMIT
            limits['a7c2.probe.result'] = PROBE_LIMIT
        requests = {}
        for name, path in paths.items():
            requests['select:' + name] = wire._Request(0x40, struct.pack('<HH', 0x1001, 15)
                                                       + b'\0' + path.encode('ascii') + b'\0', 0, 0, True)
            requests['read:' + name] = wire._Request(0x40, b'\x01\x10\x11\0\0\xff\0',
                                                    limits.get(name, 4096), None, True)
        for name, raw in self.uploads.items():
            requests['write:' + name] = wire._Request(0x40, b'\x01\x10\x10\0\0\xff\0' + raw, 0, 0, True)
        for name in owned:
            requests['remove:' + name] = wire._Request(0x40, b'\x01\x10\x12\0\0\xff', 0, 0, True)
        self.requests = MappingProxyType(requests)
        self.selected = None
        # Keep the shared whole-session cap: the later full-file readback needs
        # it. This invocation has an additional local cap, not a replacement.
        self.invocation_wire_limit = previous.wire_bytes + 8 * 1024 * 1024

    def _check(self, maximum=0):
        super()._check(maximum)
        if self.wire_bytes + maximum > self.invocation_wire_limit:
            raise ValueError('Single worker invocation wire budget exceeded')

    def _request_limit(self):
        return 65536 + wire.HEADER.size + 7

    def begin(self, name, sink=None):
        if name.startswith(('write:', 'remove:')) and self.selected != name.split(':', 1)[1]:
            self.blocked = True
            raise ValueError('Matching select required for owned temporary operation')
        return super().begin(name, sink)

    def _header_version_allowed(self, version):
        return version in (0, 3) and self.last_header[6] == 0

    def _frame_end(self):
        if self.more:
            self.phase, self.need = 'header', wire.HEADER.size
            return None
        self.active = False
        self.sequence += 1
        self.budget.check()
        if self.response != 0 or len(self.prefix) != 4:
            raise wire.CompleteResponseError('Temporary-file response rejected')
        status = struct.unpack('<I', self.prefix)[0]
        missing = self.name.startswith('read:') and status == 0x10000006 and self.total == 4
        if status and not missing:
            raise wire.CompleteResponseError('Temporary-file status rejected')
        size = self.total - 4
        if self.spec.exact is not None and size != self.spec.exact:
            raise wire.CompleteResponseError('Unexpected temporary-file response data')
        info = self.sink.finish() if self.sink is not None and size else None
        if self.sink is not None and not size:
            self.sink.close()
        self.selected = self.name[7:] if self.name.startswith('select:') else None
        self.result = {'operation': self.name, 'missing': bool(missing), 'payload': info,
                       'bytes': size, 'response_profile_physically_verified': False}
        return self.result


class _OwnedTransport:
    """Borrow the existing exact port; never create/close/dispose another handle."""
    def __init__(self, port, artifact, mode, store, archive):
        from .captureprobe import _ProbePort, J1_SERVICE_PROFILE
        if (type(port) is not _ProbePort or port.owner.profile != J1_SERVICE_PROFILE
                or port.pid != 0x0336 or not port.authenticated or not port.started
                or port.stopped or port.unknown or type(store) is not Store):
            raise ValueError('Already authenticated exact J1-owned port required')
        port._ready()
        store.check()
        _, sources = w.load_sources(archive, inventory=w.ROOT / 'research/upstream-backup-loader.lock.json')
        channel = _Channel(port.channel, artifact, mode, sources)
        key = (w.sha(artifact.binding), artifact.kind, mode)
        if artifact.kind in ('observe','boot'): key += (w.sha(artifact.blob),)
        used = getattr(port, '_worker_invocations', set())
        if key in used:
            raise ValueError('This worker/mode was already claimed on this session')
        # Never rewind counters or restore the previous request capability.
        port._worker_invocations = used | {key}
        port.channel = channel
        self.port, self.channel, self.store = port, channel, store

    @property
    def unknown(self):
        return self.port.unknown or self.port.owner.unknown or self.channel.unknown

    def stop(self, unknown=False):
        self.channel.blocked = True
        if unknown:
            self.channel._poison()
            self.port.unknown = self.port.owner.unknown = True

    def read(self, name):
        self.port.exchange('select:' + name, None)
        operation = 'read:' + name
        spec = self.channel.requests[operation]
        relative = f'evidence/read-{self.channel.calls:04d}.bin'
        sink = Sink(spec.limit, budget=self.channel.budget, store=self.store, relative=relative)
        try:
            response = self.port.exchange(operation, sink)
            info = response['payload'] or {'bytes': 0, 'sha256': w.sha(b'')}
            self.store.verify(relative, info)
            self.store.documents[relative] = info
            self.store.event('TEMP_READ_RESULT', name=name, missing=response['missing'],
                             file=relative, payload=info)
            if response['missing']:
                return None
            return self.store.read(relative, response['payload']) if response['bytes'] else b''
        finally:
            sink.close()

    def write(self, name, raw):
        if self.channel.uploads.get(name) != raw:
            raise ValueError('Write differs from bound worker/request')
        self.port.exchange('select:' + name, None)
        self.port.exchange('write:' + name, None)

    def remove(self, name):
        self.port.exchange('select:' + name, None)
        self.port.exchange('remove:' + name, None)


def _invoke(transport, artifact, mode, store):
    """Single invocation body; injected transports are only used by unit tests.

    The production entry below constructs _OwnedTransport. No cleanup is in a
    finally block; even known staging failures retain evidence for review.
    """
    if type(artifact) is not workerbuild._Built or type(store) is not Store:
        raise TypeError('Checked artifact and durable private Store required')
    contract = artifact.check()
    request = _request(artifact, mode)
    stage_name, request_name, result_name, report_bytes = PATHS[artifact.kind]
    facts = {'stage': 'PREFLIGHT', 'trigger_attempted': False, 'report_verified': False,
             'cleanup_verified': False, 'protocol_outcome_unknown': False,
             'retry_allowed': False, 'restore_verified': False, 'full_readback_verified': False}
    try:
        store.require_space(4 * 1024 * 1024)
        store.put('invocation.private.json', encoded({'schema': 'a7c2-worker-invocation/1',
            'kind': artifact.kind, 'mode': mode, 'binding': json.loads(artifact.binding),
            'worker_sha256': w.sha(artifact.blob), 'request_sha256': w.sha(request) if request is not None else None,
            'contract_sha256': w.sha(artifact.contract)}))
        store.event('INVOCATION_PREFLIGHT')
        for name in transport.channel.guard_names:
            if transport.read(name) is not None:
                raise ValueError('Existing temporary or preload state')
        store.event('TEMPORARY_NAMESPACE_ABSENT')
        expected = {stage_name: artifact.blob, 'libJit.so': artifact.blob}
        if request_name: expected[request_name] = request
        for name in (stage_name,) + ((request_name,) if request_name else ()):
            facts['stage'] = 'STAGING'
            store.event('TEMP_WRITE_INTENT', name=name, sha256=w.sha(expected[name]))
            transport.write(name, expected[name])
            if transport.read(name) != expected[name]:
                raise ValueError('Staged content differs')
            store.event('TEMP_WRITE_VERIFIED', name=name)
        facts['stage'] = 'TRIGGER'
        store.event('TRIGGER_INTENT', worker_sha256=w.sha(artifact.blob), mode=mode)
        facts['trigger_attempted'] = True
        transport.write('libJit.so', artifact.blob)
        facts['stage'] = 'REPORT'
        raw = transport.read(result_name)
        if type(raw) is not bytes or len(raw) != report_bytes:
            raise ValueError('Missing or invalid report length')
        store.put('evidence/native-report.bin', raw, limit=report_bytes)
        if artifact.kind in ('observe','boot'):
            from .runtimeobserve import PROBE_LIMIT, parse_reports
            if artifact.kind=='boot':
                from .reloadstate import parse_boot as parse_reports
            extra = transport.read('a7c2.probe.result')
            if type(extra) is not bytes or not 0 < len(extra) <= PROBE_LIMIT:
                raise ValueError('Missing observer probe report')
            store.put('evidence/probe-report.bin', extra, limit=PROBE_LIMIT)
            checked = parse_reports(raw, extra, contract)
            expected['a7c2.probe.result'] = extra
        elif artifact.kind=='wbi':
            from .reloadstate import parse_wbi
            checked=parse_wbi(raw,mode,contract)
        else:
            checked = (w.validate_program if artifact.kind == 'program' else w.validate_names)(raw, mode, contract)
        # Persistence is part of the success boundary, before any deletion.
        store.event('REPORT_VERIFIED', sha256=w.sha(raw), kind=artifact.kind, mode=mode)
        facts['report_verified'] = True
        expected[result_name] = raw
        facts['stage'] = 'CLEANUP'
        # Account for every owned file and durable host evidence before the
        # first deletion. Recheck each file immediately before its deletion;
        # retain the main report until worker/request/probe cleanup succeeds.
        cleanup = (('libJit.so', stage_name, 'a7c2.probe.result', result_name) if artifact.kind in ('observe','boot')
                   else ('libJit.so', stage_name, request_name, result_name))
        for name in cleanup:
            actual = transport.read(name)
            if actual is not None and actual != expected[name]:
                raise ValueError('Temporary content changed; preserve all evidence')
        for name, info in tuple(store.documents.items()):
            store.verify(name, info)
        store.event('CLEANUP_PREFLIGHT_VERIFIED')
        for name in cleanup:
            actual = transport.read(name)
            if actual is not None:
                if actual != expected[name]:
                    raise ValueError('Temporary content changed; preserve it')
                store.event('TEMP_REMOVE_INTENT', name=name, sha256=w.sha(actual))
                transport.remove(name)
            if transport.read(name) is not None:
                raise ValueError('Temporary removal unconfirmed')
            store.event('TEMP_ABSENCE_VERIFIED', name=name)
        for name, info in tuple(store.documents.items()):
            store.verify(name, info)
        store.event('INVOCATION_COMPLETE')
        facts.update(stage='COMPLETE', cleanup_verified=True)
        if artifact.kind in ('observe','boot') and not checked['runtime_already_ST']:
            transport.stop()  # Known observation outside first-trial scope: no next mutation.
            facts['first_trial_scope_rejected'] = True
            store.event('OBSERVATION_OUTSIDE_FIRST_TRIAL_SCOPE', slot=checked['slot'])
        return {'schema': 'a7c2-worker-invocation-result/1', **facts, 'report': checked,
                'camera_exit_verified': False, 'installation_complete': False}
    except BaseException as error:
        unknown = transport.unknown or (facts['trigger_attempted'] and not facts['report_verified'])
        transport.stop(unknown=unknown)
        facts.update(protocol_outcome_unknown=unknown, error_type=type(error).__name__)
        try:
            store.event('INVOCATION_STOPPED', **facts)
        except BaseException:
            pass  # Preserve the preceding durable intent; never retry camera I/O.
        raise InvocationStopped(dict(facts)) from error


def _invoke_on_port(port, artifact, mode, directory, archive):
    """Internal integration seam, NOT an install/preflight authorization API.

    A future reviewed outer executor supplies the owned session and confirmed
    operation scope. This function is not connected to any device CLI.
    """
    store = Store(directory)
    transport = None
    try:
        transport = _OwnedTransport(port, artifact, mode, store, archive)
        result = _invoke(transport, artifact, mode, store)
        store.put('result.private.json', encoded(result))
        store.close()
        return result
    except BaseException:
        if transport is not None:
            transport.stop()
        raise
    finally:
        store.close()
