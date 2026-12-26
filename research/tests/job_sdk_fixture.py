"""Synthetic whole-job SDK, deliberately non-executable worker bytes.

Only public, self-made fixtures. Never constructs a native backend, enumerates
USB, opens a real bundle or executes ARM code. Faults occur at the SDK seam;
the production job, framing, parsers, stores and comparisons run unchanged.
"""
from array import array
from contextlib import ExitStack, closing, contextmanager
from dataclasses import replace
import json
import fcntl
import os
import struct
from types import SimpleNamespace
from unittest.mock import patch

from lutphoto import jobrun, jobcapacity, jobreceipt, workerinvoke, workerbuild
from lutphoto.capturecontrol import Cancellation
from lutphoto.capturesignals import SignalCancellation
from lutphoto.captureevidence import _read_receipt
from lutphoto.io import write_bytes_new
from lutphoto.capturemac import _Key, SERVICE, NORMAL
from lutphoto.captureprobe import _ProbePort, J1_SERVICE_PROFILE
from lutphoto.capturestore import Store, encoded, _private, _parent
from research.tests import test_slotsettings as settings, test_reloadstate as reload
from research.tests import test_runtimeobserve as observe, test_workerinvoke as worker


def rebound(art, binding, **updates):
    contract = {**art.check(), **updates}
    raw = b'OWN-NONEXECUTABLE-' + art.kind.encode() + encoded(contract)
    build = json.loads(art.build)
    build.update(sha256=jobrun.w.sha(raw), bytes=len(raw),
                 contract_sha256=jobrun.w.sha(encoded(contract)),
                 binding_sha256=jobrun.w.sha(encoded(binding)))
    return replace(art, blob=raw, contract=encoded(contract), binding=encoded(binding), build=encoded(build))


def fixture(route='install', *, changes=3, program_change=True):
    phase = {'install':'forward', 'restore':'reverse', 'undo_before_program':'reverse_before_program',
             'verify_target':'reverse', 'verify_source':'forward'}[route]
    plan, source, observers = settings.fixture(phase, changes)
    source.update({'appFw.so':b'A'*4096, 'cpapp-b.bin':b'C'*8192})
    target = {name: (raw[:-1]+b'T' if name not in jobrun.w.NAMES or program_change else raw)
              for name, raw in source.items()}
    def inventory(data):
        return {name:{'bytes':len(raw), 'sha256':jobrun.w.sha(raw)} for name,raw in data.items()}
    src, dst = inventory(source), inventory(target)
    phase_files = {**(dst if phase == 'reverse' else src),
                   **{n:v for n,v in dst.items() if n not in jobrun.w.NAMES}}
    plan = replace(plan, files=phase_files)
    program = rebound(worker.artifact(), plan.binding,
                      before={n:src[n]['sha256'] for n in jobrun.w.NAMES},
                      after={n:dst[n]['sha256'] for n in jobrun.w.NAMES})
    names = rebound(worker.artifact('names'), plan.binding,
                    AP=src['appFw.so']['sha256'], target_AP=dst['appFw.so']['sha256'])
    schedule = jobrun._Schedule(route, plan, src, dst,
                               {'program':program.check(), 'names':names.check()}, program_change)
    if schedule.verifying:
        schedule = replace(schedule, phase=replace(plan, files=schedule.final_files))
    def boot(nonce, disk_state):
        disk = src if disk_state == 'source' else dst
        memory = src if schedule.entry_state == 'source' else dst
        return rebound(reload.artifact(nonce=nonce), plan.binding,
                       memory_state=schedule.entry_state, disk_state=disk_state,
                       AP_sha256=disk['appFw.so']['sha256'], CP_sha256=disk['cpapp-b.bin']['sha256'],
                       memory_AP_sha256=memory['appFw.so']['sha256'])
    arts = {'entry':boot(3, schedule.entry_state)}
    if not schedule.verifying:
        arts.update(names=names, reload_before=boot(4,schedule.final_state),
                    reload_after=boot(5,schedule.final_state))
        if program_change and route != 'undo_before_program': arts['program'] = program
        for name, art in zip(('settings_before','settings_after'), observers):
            arts[name] = rebound(art, plan.binding,
                                AP_sha256=phase_files['appFw.so']['sha256'], AP_bytes=4096,
                                CP_sha256=phase_files['cpapp-b.bin']['sha256'])
        arts['wbi'] = rebound(reload.artifact('wbi'), plan.binding,
                             AP_sha256=schedule.final_files['appFw.so']['sha256'],
                             CP_sha256=schedule.final_files['cpapp-b.bin']['sha256'])
    return schedule, source, target, arts


class SimulatedUSBError(Exception):
    errno = 32
    backend_error_code = -9


class Session(ExitStack):
    def __init__(self, root, route='install', *, retained=True, image_mode=2,
                 changes=3, program_change=True, fault=None, simulate_auth=False):
        super().__init__()
        self.schedule,self.source,self.target,self.arts = fixture(route, changes=changes, program_change=program_change)
        self.fault,self.retained,self.image_mode = fault,retained,image_mode
        self.boot_id = b'11111111-2222-3333-4444-555555555555\n'
        self.pending,self.packets,self.triggers,self.controls = [],[],[],[]
        self.selected,self.temp,self.now = None,{},0.0
        entry = self.target if self.schedule.entry_state == 'target' else self.source
        if route == 'undo_before_program':
            entry = {**self.source, **{n:v for n,v in self.target.items() if n not in jobrun.w.NAMES}}
        self.memory = settings.Memory(self.schedule.phase,entry)
        self.enter_context(patch.object(jobrun.w,'load_sources',return_value=({},worker.SOURCES)))
        self.enter_context(patch.object(worker.q.wire.programidentity,'_load_policy',
            return_value=SimpleNamespace(sources=[SimpleNamespace(kind='stock',ap_bytes=4096,cp_bytes=8192)])))
        channel = jobcapacity._new_channel('synthetic-only',self.schedule,clock=lambda:self.now)
        device = object()
        self.host = SimpleNamespace(budget=channel.budget, blocked=False, check=channel.budget.check,
                                    cancel=SimpleNamespace(requested=False),owners=[])
        self.owner = SimpleNamespace(key=_Key(SERVICE, 1, (2, 3), 5),host=self.host,device=device,
            profile=J1_SERVICE_PROFILE,incoming=0x83,outgoing=4,closed=False,unknown=False,
            transition=False,claimed=True,close_ok=False)
        self.host.owners.append(self.owner)
        self.host.ops = SimpleNamespace(write=self.write,read=self.read,control=self.control,
            descriptor=lambda _:J1_SERVICE_PROFILE,clock=lambda:self.now,
            _runtime=lambda:(SimpleNamespace(USBError=SimulatedUSBError),))
        self.host.departing = self.departing
        self.host.normal_return = self.normal_return
        self.port = _ProbePort(self.owner,channel,{})
        if simulate_auth:
            # Two isolated transcript drivers use self-made keys and share the
            # already allocated whole-job budget. Neither has a USB backend.
            from research.tests.test_captureauth import KEYS, tape
            from lutphoto.captureauth import _RawAuth
            try:
                for pid in (0x0e8a, 0x0336):
                    auth = _RawAuth(tape(pid), KEYS, channel.budget)
                    auth.control()
                    auth.authenticate()
                if channel.budget.used != jobcapacity.AUTH_BYTES:
                    raise ValueError('Both simulated handshakes must be fully accounted for')
            except BaseException:
                self.close()
                raise
        self.port.started = self.port.authenticated = True
        self.store = Store(root,events_limit=1024)
        self.callback(self.store.close)

    def trigger(self, raw):
        name,art = next((n,a) for n,a in self.arts.items() if a.blob == raw)
        request = workerinvoke.PATHS[art.kind][1]
        mode = struct.unpack('<8sII',self.temp[request])[1] if request else 0
        self.triggers.append((name,mode))
        if self.fault == ('trigger',name,mode): raise TimeoutError('synthetic trigger reply lost')
        if art.kind == 'boot':
            result,probe = reload.boot_reports(art,self.image_mode,self.boot_id)
            self.temp['a7c2.probe.result'] = probe
        elif art.kind == 'observe':
            result,probe = observe.reports(art)
            self.temp['a7c2.probe.result'] = probe
        elif art.kind == 'wbi':
            result = reload.wbi_report(mode)
            if mode:self.image_mode = 0
        else:
            result = worker.report(art,mode)
            if mode:
                data = self.target if mode == 1 else self.source
                self.memory.data.update({n:v for n,v in data.items()
                    if (n in jobrun.w.NAMES) == (art.kind == 'program')})
        self.temp[workerinvoke.PATHS[art.kind][2]] = result
        if not self.retained:del self.temp['libJit.so']

    def write(self, handle, ep, raw, timeout):
        assert handle is self.owner.device and ep == 4 and 0 < timeout <= 5000
        length,pfunc,seq,*flags = struct.unpack('<IHH4B',raw[:12])
        assert length == len(raw)-12 and pfunc == 0x40 and flags == [0]*4
        assert seq == len(self.packets)+1
        self.packets.append(raw)
        family,command = struct.unpack('<HH',raw[12:16]); payload = raw[16:]
        if family == 0x603:
            if command == 5:body = self.memory.snapshot('ram' if payload == b'\1' else 'saved')
            elif command == 1:body = self.memory.property(struct.unpack('<I',payload)[0])
            elif command == 2:
                self.memory.enabled = True
                self.memory.write(struct.unpack_from('<I',payload)[0],payload[4:]); body = b''
                if self.fault == 'setting-write':raise TimeoutError('synthetic setting reply lost')
            elif command == 3:
                assert payload == b'\xcf\x02'
                self.memory.enabled = True; self.memory.save(); body = b''
                if self.fault == 'save':raise TimeoutError('synthetic save reply lost')
            else:raise AssertionError('Unexpected setting command')
        else:
            assert family == 0x1001; status = 0; body = b''
            if command == 15:self.selected = payload[1:-1].decode().rsplit('/',1)[-1]
            elif command == 17:
                value = self.memory.data.get(self.selected,self.temp.get(self.selected))
                if value is None:status = 0x10000006
                else:body = value
            elif command == 16:
                self.temp[self.selected] = payload[3:]
                if self.selected == 'libJit.so':self.trigger(payload[3:])
            elif command == 18:
                if self.fault == 'cleanup':raise TimeoutError('synthetic cleanup reply lost')
                del self.temp[self.selected]
            else:raise AssertionError('Unexpected file command')
            body = struct.pack('<I',status)+body
        self.pending.append(struct.pack('<IHH4B',len(body),0x40,seq,3,0,0,0))
        self.pending.extend(body[i:i+32768] for i in range(0,len(body),32768))
        return len(raw)

    def read(self, handle, ep, maximum, timeout):
        assert handle is self.owner.device and ep == 0x83 and 0 < timeout <= 5000
        raw = self.pending.pop(0); assert len(raw) <= maximum
        return array('B',raw)

    def control(self, handle, *args):
        assert handle is self.owner.device
        self.controls.append(args)
        if self.fault == 'stop-pipe':raise SimulatedUSBError()
        if self.fault == 'stop-timeout':raise TimeoutError('synthetic stop timeout')
        return 0

    def departing(self, owner):
        assert owner is self.owner and len(self.controls) == 1
        self.owner.closed = self.owner.close_ok = True

    def normal_return(self):
        assert self.owner.closed
        if self.fault == 'return':raise TimeoutError('synthetic normal return absent')
        return {'pid': NORMAL, 'bus': self.owner.key.bus, 'ports': list(self.owner.key.ports), 'address': 8}

    def execute(self, **kwargs):
        self.result = jobrun._execute(self.port,'synthetic-only',self.schedule,self.store,
                                      self.schedule.phase.identity,self.arts,execution_kind='synthetic',**kwargs)
        return self.result


@contextmanager
def _simulation_lease(directory):
    # Jobs in one private test workspace share an inode across processes.
    _, parent = _parent(directory)
    try:
        _private(os.fstat(parent), True)
        fd = os.open('simulation.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                     0o600, dir_fd=parent)
        try:
            _private(os.fstat(fd))
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)
    finally:
        os.close(parent)


@contextmanager
def delivered_session(directory, route='install', **options):
    """Exercise host cleanup with a private test lock and real process signal handlers."""
    files = jobreceipt.ClosedJobFiles(directory, directory.with_suffix('.close.json'))
    token = Cancellation()
    signals = SignalCancellation(token)
    with signals:
        with _simulation_lease(directory):
            token.check()
            with Session(directory, route, **options) as session:
                session.host.cancel = token
                check_budget = session.host.check
                def check():
                    token.check()
                    check_budget()
                session.host.check = check
                with closing(jobreceipt.CloseReceipt(files.receipt, session.store)) as receipt:
                    yield session
                    token.check()
                    receipt.publish(session.result)
                seal = _read_receipt(files.receipt)
    token.check()
    if not signals.restoration_confirmed:
        raise ValueError('Process signal handlers were not restored')
    pending = files.delivery.with_name(files.delivery.name + '.pending')
    write_bytes_new(pending, encoded(jobreceipt._simulation_delivery(seal)))
    os.link(pending, files.delivery)
    # Readers require a single link. A crash here preserves both names as
    # evidence of incomplete publication. Only a confirmed link can advance.
    pending.unlink()
