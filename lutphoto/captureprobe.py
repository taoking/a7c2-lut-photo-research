"""Single snapshot or service-interface observation; no program/resource writes.

QAQLeonard 3.0.3 service-first identity, ma1co Senser/BK4 and ajalt hash
provenance: ACKNOWLEDGEMENTS.md. Uses the existing owned transport, fixed
authentication and bounded receiver. Import/help perform no device operation.
This separate result never substitutes for the full capture receipt.
"""
from array import array
from dataclasses import dataclass
import secrets
import sys

from . import capturecamera as c, captureexecution as x, captureidentity as identity
from . import captureauth as a, captureowned as o, bk4
from .capturecontrol import Cancellation
from .capturesignals import SignalCancellation
from .capturestore import Budget, Store, Sink, encoded

SCHEMA='a7c2-service-probe-result/7'
CLI_SCHEMA='a7c2-service-probe-cli-result/7'
SNAPSHOT='evidence/service-identity.bin'
UNPROVEN=('normal_identity_rechecked','program_fingerprints_verified','complete_backup',
          'restore_verified','write_plan_enabled','resume_allowed')


def _location(key):
    return {'pid':key.pid,'bus':key.bus,'ports':list(key.ports),'address':key.address}


@dataclass(frozen=True)
class _Power:
    battery_percent: int | None
    maintained_power: bool

    def __post_init__(self):
        if type(self.maintained_power) is not bool:raise ValueError('Explicit power declaration required')
        if self.maintained_power:
            if self.battery_percent is not None:raise ValueError('Choose one power declaration')
        elif type(self.battery_percent) is not int or not 50<=self.battery_percent<=100:
            raise ValueError('Actual percentage or maintained high-battery USB power required')

    def report(self):
        return {'mode':'maintained-high-battery-usb' if self.maintained_power else 'declared-percentage',
                'battery_percent':self.battery_percent,'automatically_measured':False}


class _ProbeHost(o.m._Host):
    """Same ownership/port rules, with explicitly absent initial body identity."""
    def __init__(self,ops,event,*,firmware,power,budget,cancel,wait):
        if type(firmware) is not str or firmware!='2.01' or type(power) is not _Power:
            raise ValueError('Supported firmware and explicit probe power required')
        self.power=power
        self._initialize(ops,event,firmware=firmware,battery_percent=power.battery_percent,
                         budget=budget,cancel=cancel,wait=wait)

    def _profile_endpoints(self,profile,pid):
        # J1 observed this exact ordered service layout. Pinned GenericUsbDriver
        # uses pair 0 for auth/Senser packets and pair 1 for read/writeTerminal.
        # Keep the full descriptor for every subsequent equality check. Other
        # multi-pair layouts and the complete-capture host remain unaccepted.
        if pid==o.m.SERVICE and profile==J1_SERVICE_PROFILE:
            _interface_observation(profile)  # Exact numeric types, including no bool aliases.
            return 0x81,0x02
        return super()._profile_endpoints(profile,pid)

    def normal(self):
        if self.stage!='NEW':raise RuntimeError('No second probe entry')
        self.stage='INITIAL_ATTEMPT'
        try:
            key=self._unique(o.m.NORMAL);self._unmount();self._unique(o.m.NORMAL,expected=key)
            owner=self._open(key)
            model=self.step('USB_PRODUCT_MODEL',lambda:_model(owner))
            # None means unknown body identity, not a substitute hash. Only the
            # inherited location/transition mechanics consume this tuple.
            self.initial=(key,None);self.stage='NORMAL_OPEN'
            return owner,model
        except BaseException:self.blocked=True;raise

    def normal_return(self):
        if self.stage!='SERVICE_DEPARTED' or any(not p.closed for p in self.owners):
            raise RuntimeError('Close service owner before passive return observation')
        self.stage='RETURN_ATTEMPT'
        key=self._wait(o.m.NORMAL)
        self._unique(o.m.NORMAL,expected=key)
        self.stage='RETURN_OBSERVED'
        return _location(key)  # No new configuration, claim, MSC query or authentication.

    def observe_service_interface(self):
        """One existing descriptor read, then stop before service claim/auth.

        The ordinary owner is already closed. This deliberately does not claim
        service or send STOP; local disposal cannot certify a normal USB return.
        """
        if self.stage!='NORMAL_DEPARTED' or any(not p.closed for p in self.owners):
            raise RuntimeError('Close normal owner before interface observation')
        try:
            key=self._wait(o.m.SERVICE)
            def adopt():
                owner=o.m._Owner(self,key,self.ops.open(key));self.owners.append(owner);return owner
            owner=self.step('OPEN_HANDLE',adopt)
            owner.profile=self.step('DESCRIPTOR',lambda:self.ops.descriptor(owner.device))
            observed=_interface_observation(owner.profile)
            self.stage='SERVICE_INTERFACE_OBSERVED'
            return observed
        finally:
            self.blocked=True  # No later claim/auth, even for an accepted profile.


INTERFACE_FIELDS=('vendor','product','interface','alternate','class','subclass','protocol')
J1_SERVICE_PROFILE=(0x054c,0x0336,0,0,255,0,0,((0x81,2),(0x02,2),(0x83,2),(0x04,2)))


def _interface_observation(value):
    """Bounded numeric copy of an already-returned descriptor; never any I/O."""
    if (type(value) is not tuple or len(value)!=8
            or any(type(n) is not int or not 0<=n<=(65535 if i<2 else 255)
                   for i,n in enumerate(value[:7]))
            or type(value[7]) is not tuple or len(value[7])>32
            or any(type(ep) is not tuple or len(ep)!=2
                   or any(type(n) is not int or not 0<=n<=255 for n in ep) for ep in value[7])):
        raise ValueError('Unrepresentable bounded interface observation')
    endpoints=value[7]
    checks={'sony_vendor':value[0]==0x054c,'service_product':value[1]==o.m.SERVICE,
            'interface_zero':value[2]==0,'alternate_zero':value[3]==0,'vendor_class':value[4]==255,
            'exactly_two_endpoints':len(endpoints)==2,
            'bulk_endpoints':all(kind==2 for _,kind in endpoints),
            'valid_endpoint_addresses':all(not address&0x70 and 0<address<=0x8f and address&15
                                          for address,_ in endpoints),
            'one_in_one_out':sum(bool(address&0x80) for address,_ in endpoints)==1
                             and sum(not address&0x80 for address,_ in endpoints)==1}
    try:o.m._profile(value,o.m.SERVICE);accepted=True
    except ValueError:accepted=False
    if accepted!=all(checks.values()):raise RuntimeError('Interface comparison differs from fixed guard')
    return {'schema':'a7c2-service-interface-observation/1','source':'first-service-descriptor',
            'fields':dict(zip(INTERFACE_FIELDS,value[:7])),
            'endpoints':[{'address':address,'attributes':kind} for address,kind in endpoints],
            'checks':checks,'profile_accepted':accepted}


def _model(owner):
    """Two bounded standard USB string reads; no storage/Sony model query."""
    host=owner.host
    index=owner.device.iProduct
    if type(index) is not int or not 1<=index<=255:raise ValueError('USB product string index required')
    def string(index,language):
        try:
            host.check()
            if owner.closed or owner.unknown or not owner.claimed or host.ops.descriptor(owner.device)!=owner.profile:
                raise ValueError('Current claimed descriptor required')
            timeout=min(5000,int((host.budget.deadline-host.ops.clock())*1000))
            if timeout<=0:raise TimeoutError('Product observation deadline expired')
            raw=host.ops.control(owner.device,0x80,6,0x0300|index,language,254,timeout)
            host.check()
            if (type(raw) not in (bytes,array) or type(raw) is array and raw.typecode!='B'
                    or not 4<=len(raw)<=254 or len(raw)%2):raise ValueError('Bounded USB string bytes required')
            if type(raw) is array:raw=raw.tobytes()
            if raw[0]!=len(raw) or raw[1]!=3:raise ValueError('Complete USB string descriptor required')
            if host.ops.descriptor(owner.device)!=owner.profile:raise ValueError('Product descriptor changed')
            host.budget.accept(len(raw));return raw[2:]
        except BaseException:owner.unknown=True;raise
    language=int.from_bytes(host.step('USB_STRING_LANGIDS',lambda:string(0,0))[:2],'little')
    if not language:raise ValueError('USB language required')
    model=host.step('USB_PRODUCT_STRING',lambda:string(index,language)).decode('utf-16-le')
    if model!=identity.MODEL:raise ValueError('Observed USB model unsupported')
    return model


@dataclass(frozen=True)
class _Prepared:
    directory: object
    firmware: str
    power: _Power
    policy: object
    channel: object
    keys: object
    service_interface_only: bool = False


def _prepare(archive,directory,*,firmware,power,service_interface_only=False):
    if (type(firmware) is not str or firmware!='2.01' or type(power) is not _Power
            or type(service_interface_only) is not bool):
        raise ValueError('Explicit probe declarations required')
    policy,channel=x._source_preflight(archive,directory,resources=False)
    _,keys=a._keys(archive)  # All pinned source/key work finishes before native construction.
    channel.requests={'ram':channel.requests['ram']}
    channel.guard_names=()
    channel.wire_limit=bk4.MAX_SNAPSHOT+65536
    return _Prepared(directory,firmware,power,policy,channel,keys,service_interface_only)


class _ProbePort(o._OwnedPort):
    """Limited START/STOP transitions with provisional PIPE outcomes.

    Normal rule: YuuLuo f124d87 service_probe.start; see round 78. Pinned
    QAQLeonard/ma1co start() also tolerates service control failures. Here only
    exact SDK USBError -9/errno 32 is provisional, and service requires the
    exact J1-observed layout. Both require the full following authentication.
    Descriptor checks and postchecks are outside the control exception scope.
    No retry, clear-halt, reset, synthetic ACK or clearing of unknown flags.
    The STOP rule additionally needs a validated snapshot and same-port normal
    return; a disappearing service interface is not queried after STOP.
    """
    def __init__(self,owner,channel,observation):
        super().__init__(owner,channel)
        self.start_observation=observation;self.start_pending=False
        self.stop_pending=False

    def normal_start(self):
        return self._start(o.m.NORMAL)

    def service_start(self):
        return self._start(o.m.SERVICE)

    def _start(self,expected):
        observation=self.start_observation
        try:
            if self.pid!=expected or self.started or self.stopped or self.authenticated:
                raise RuntimeError('One first START on the expected owner only')
            self.started=True
            observation['boundary']='PRECHECK';self._ready()
            ops=self.owner.host.ops
            usb_error=ops._runtime()[0].USBError
            remaining=int((self.budget.deadline-self.budget.clock())*1000)
            if remaining<=0:raise TimeoutError('START deadline expired')
            observation['boundary']='CONTROL';observation['control_status']='UNKNOWN'
            try:
                value=ops.control(self.owner.device,*a.START,b'',min(5000,remaining))
            except Exception as error:
                # Only the SDK call above can produce the provisional status.
                if (type(error) is not usb_error or type(error.backend_error_code) is not int
                        or error.backend_error_code!=-9 or type(error.errno) is not int or error.errno!=32
                        or expected==o.m.SERVICE and self.owner.profile!=J1_SERVICE_PROFILE):raise
                observation['control_status']='PIPE';self.start_pending=True
            else:
                if type(value) is not int or value!=0:raise ValueError('Explicit zero-length START required')
                observation['control_status']='ACK'
            observation['boundary']='POSTCHECK';self._ready()
            observation['boundary']='COMPLETE'
        except BaseException:
            self.unknown=self.owner.unknown=True;raise

    def service_stop(self, observation, *, snapshot_validated):
        """One transition request; a precise PIPE needs same-port return proof.

        The service descriptor is checked before STOP. After this request the
        interface may cease to exist, so only host deadline/cancellation checks
        run before disposal and the existing passive normal-return observation.
        """
        try:
            observation['boundary']='PRECHECK'
            if (self.pid!=o.m.SERVICE or not self.authenticated or not self.started or self.stopped
                    or not self.channel.exit_claimed or self.channel.active or self.channel.unknown):
                raise RuntimeError('One healthy service STOP required')
            self.stopped=True;self._ready()
            ops=self.owner.host.ops;usb_error=ops._runtime()[0].USBError
            remaining=int((self.budget.deadline-self.budget.clock())*1000)
            if remaining<=0:raise TimeoutError('STOP deadline expired')
            observation['boundary']='CONTROL';observation['control_status']='UNKNOWN'
            try:value=ops.control(self.owner.device,*a.STOP,b'',min(5000,remaining))
            except Exception as error:
                if (snapshot_validated is not True or self.owner.profile!=J1_SERVICE_PROFILE
                        or type(error) is not usb_error or type(error.backend_error_code) is not int
                        or error.backend_error_code!=-9 or type(error.errno) is not int or error.errno!=32):raise
                observation['control_status']='PIPE';self.stop_pending=True
            else:
                if type(value) is not int or value!=0:raise ValueError('Explicit zero-length STOP required')
                observation['control_status']='ACK'
            observation['boundary']='POSTCHECK';self.owner.host.check()
            observation['boundary']='COMPLETE'
        except BaseException:
            self.unknown=self.owner.unknown=True;raise


class _ProbeAuthView(o.r._AuthView):
    """Clear stale transport observations before the existing auth guards."""
    def write(self,raw,timeout_ms):
        self._port.io_observation=None
        return super().write(raw,timeout_ms)

    def read(self,maximum,timeout_ms):
        self._port.io_observation=None
        return super().read(maximum,timeout_ms)


class _Run:
    def __init__(self,prepared,host,store,result):
        self.prepared,self.host,self.store,self.result=prepared,host,store,result
        self.channel=prepared.channel
        self.ports=[];self.auth=[];self.service=None;self.stage='INITIAL'

    def event(self,name,**details):
        # Existing host wait names carry MODELED for historical reasons. This
        # separate journal states observations, never upgrades a legacy graph.
        name={'HOST_WAIT_BEGIN_MODELED':'USB_WAIT_BEGIN','HOST_WAIT_END_MODELED':'USB_WAIT_END'}.get(name,name)
        if name=='HOST_INTENT':self.result['last_host_operation']=details['operation']
        try:self.store.event(name,**details)
        except BaseException:self.host.blocked=True;raise

    def action(self,name,fn):
        self.stage=name;self.host.check();self.event('INTENT',operation=name)
        value=fn();self.host.check();self.event('ACK',operation=name);return value

    @property
    def unknown(self):
        return (self.channel.unknown or any(p.unknown for p in self.ports+self.auth+self.host.owners)
                or any(isinstance(p,_ProbePort) and (p.start_pending or p.stop_pending) for p in self.ports))

    def authenticate(self,owner,label):
        port=_ProbePort(owner,self.channel,self.result[label.lower()+'_start'])
        self.ports.append(port)
        auth=a._RawAuth(_ProbeAuthView(port),self.prepared.keys,self.channel.budget);self.auth.append(auth)
        self.stage=label+'_START';self.host.check();self.event('INTENT',operation=self.stage)
        (port.normal_start if label=='NORMAL' else port.service_start)();self.host.check()
        if port.start_pending:
            self.event(label+'_START_PIPE',errno=32,backend_error_code=-9,authentication_required=True)
        else:self.event('ACK',operation=self.stage)
        def verify():
            auth.authenticate();self.host.check();port.authenticated=True
            port.start_pending=False
            self.result['facts'][label.lower()+'_authenticated']=True
        self.action(label+'_VERIFY',verify)
        return port,auth

    def authentication_failure(self):
        if self.stage not in ('NORMAL_VERIFY','SERVICE_VERIFY') or not self.auth:return None
        auth=self.auth[-1]
        if auth.position is None:return None
        value=auth.position.copy()
        # A precheck failure precedes the driver and must not reuse prior I/O.
        transport=self.ports[-1].io_observation if value['boundary']!='AUTH_PRECHECK' else None
        value['transport']=None if transport is None else transport.copy()
        return value

    def material_failure(self):
        if self.stage!='READ_RAM_SNAPSHOT' or not self.ports:return None
        channel=self.channel;port=self.ports[-1]
        header=channel.last_header
        return {'exchange_step':getattr(port,'exchange_step',None),'validation':channel.validation,
                'phase':getattr(channel,'phase',None),'requests':channel.calls,'read_results':channel.feeds,
                'wire_bytes':channel.wire_bytes,'frames':getattr(channel,'frames',0),
                'expected_pfunc':channel.requests['ram'].pfunc,'expected_sequence':channel.header_sequence_expected,
                'next_read_bytes':getattr(channel,'need',None),'payload_bytes':getattr(getattr(channel,'sink',None),'size',0),
                'header':None if header is None else dict(zip(('size','pfunc','sequence','version','micon','offset','response'),header)),
                'transport':None if port.io_observation is None else port.io_observation.copy()}

    def body(self):
        owner,model=self.action('NORMAL_MODEL',self.host.normal)
        self.result['observations']['usb_model']=model
        self.result['observations']['initial_location']=_location(owner.key)
        self.authenticate(owner,'NORMAL')
        self.action('NORMAL_DEPART',lambda:self.host.departing(owner))
        if self.prepared.service_interface_only:
            self.result['observations']['service_interface']=self.action(
                'SERVICE_INTERFACE',self.host.observe_service_interface)
            return
        owner=self.action('SERVICE_ARRIVAL',self.host.service)
        port,self.service=self.authenticate(owner,'SERVICE')
        self.channel._probe_ram_version3 = owner.profile == J1_SERVICE_PROFILE
        spec=self.channel.requests['ram']
        sink=Sink(spec.limit,exact=spec.exact,budget=self.channel.budget,store=self.store,relative=SNAPSHOT)
        try:self.result['snapshot']=self.action('READ_RAM_SNAPSHOT',lambda:port.exchange('ram',sink))['payload']
        finally:sink.close()
        self.stage='DECODE_SERVICE_IDENTITY'
        raw=self.store.read(SNAPSHOT,self.result['snapshot'])
        observed=identity.from_snapshot(raw,model=model)
        self.result['observations']['service_identity']=observed
        self.result['facts']['snapshot_validated']=True
        self.event('SERVICE_IDENTITY_PARSED',source=observed['serial_source'])

    def exit(self):
        facts=self.result['facts']
        if (not facts['service_authenticated'] or facts['service_stop_attempted']
                or self.unknown or self.host.blocked or self.host.cancel.requested):return
        self.channel.claim_exit()
        port=self.ports[-1];observation=self.result['service_stop']
        self.stage='SERVICE_STOP';self.host.check();self.event('INTENT',operation=self.stage)
        facts['service_stop_attempted']=True
        port.service_stop(observation,snapshot_validated=facts['snapshot_validated'])
        if port.stop_pending:
            self.event('SERVICE_STOP_PIPE',errno=32,backend_error_code=-9,normal_return_required=True)
        else:
            self.event('ACK',operation=self.stage)
            facts['service_stop_confirmed']=True;observation['confirmation']='CONTROL_ACK'
        self.action('SERVICE_DEPART',lambda:self.host.departing(self.host.owners[-1]))
        returned=self.action('PASSIVE_NORMAL_RETURN',self.host.normal_return)
        self.result['observations']['returned_location']=returned
        facts['normal_usb_reappeared']=True
        if port.stop_pending:
            observation['confirmation']='NORMAL_RETURN'
            facts['service_stop_confirmed']=True;port.stop_pending=False


def _failure(result,stage,error,*,authentication=None,material=None):
    # Types and bounded numbers only; no exception text, payloads or paths.
    item={'stage':stage,'reason_type':x._error_name(error),'host_operation':result['last_host_operation']}
    item['start_boundary']=(result[stage.lower()]['boundary'] if stage in ('NORMAL_START','SERVICE_START') else None)
    item['stop_boundary']=result['service_stop']['boundary'] if stage=='SERVICE_STOP' else None
    item['authentication']=authentication
    item['material']=material
    for name in ('errno','backend_error_code'):
        try:value=getattr(error,name,None)
        except BaseException:value=None
        item[name]=value if type(value) is int and -65536<=value<=65536 else None
    result['errors'].append(item)


def _execute(prepared,host):
    p=prepared
    if (type(prepared) is not _Prepared or type(host) is not _ProbeHost or type(host.ops) is not o.m._NativeOps
            or host.used or host.event is not None or host.owners or not host.wait_enabled
            or host.budget is not p.channel.budget or set(p.channel.requests)!={'ram'}
            or host.power is not p.power or host.firmware_declared!=p.firmware
            or type(p.service_interface_only) is not bool):
        raise TypeError('Fresh fixed probe assembly required')
    result={'schema':SCHEMA,'private_report':True,'job_id':secrets.token_hex(16),
        'source':{'commit':p.policy.commit,'archive_sha256':p.policy.archive_sha},
        'operation_mode':'service-interface-only' if p.service_interface_only else 'snapshot',
        'declared':{'model':identity.MODEL,'firmware':p.firmware,'power':p.power.report()},
        'normal_start':{'policy':'normal-start-pipe-32-v1','control_status':'NOT_ATTEMPTED','boundary':None},
        'service_start':{'policy':'j1-layout-service-start-pipe-32-v1','control_status':'NOT_ATTEMPTED','boundary':None},
        'service_stop':{'policy':'j1-snapshot-stop-pipe-return-v1','control_status':'NOT_ATTEMPTED','boundary':None,'confirmation':None},
        'phase':'NEEDS_REVIEW','snapshot':None,'journal':None,'last_host_operation':None,'host_diagnostics':[],
        'observations':dict.fromkeys(('usb_model','service_identity','initial_location','returned_location','service_interface')),
        'facts':dict.fromkeys(('device_attempted','normal_authenticated','service_authenticated','snapshot_validated',
            'service_stop_attempted','service_stop_confirmed','normal_usb_reappeared','protocol_outcome_unknown'),False),
        'unproven':dict.fromkeys(UNPROVEN,False),
        'cleanup':dict.fromkeys(('owners','job_store','global_lease','signal_handlers'),False),'errors':[]}
    scope=SignalCancellation(host.cancel);store=run=None;entered=False
    try:
        with scope:
            try:
                host.__enter__();entered=True
                store=Store(p.directory,events_limit=512)
                run=_Run(prepared,host,store,result);host.event=run.event
                store.require_space(bk4.MAX_SNAPSHOT+512*16384+131072)
                run.event('SERVICE_PROBE_CONTEXT',job_id=result['job_id'],source=result['source'],declared=result['declared'])
                try:
                    result['facts']['device_attempted']=True;run.body()
                except BaseException as error:_failure(result,run.stage,error,authentication=run.authentication_failure(),material=run.material_failure())
                try:run.exit()
                except BaseException as error:_failure(result,run.stage,error)
            except BaseException as error:_failure(result,'SETUP',error)
            finally:
                if run is not None and run.unknown:host.blocked=True
                # Close owners while the journal is still open, then the job,
                # then the global lease. No uncertain close is retried.
                for owner in reversed(host.owners):
                    try:owner.close()
                    except BaseException as error:_failure(result,'OWNER_CLOSE',error)
                if store is not None:
                    result['journal']={'records':store.seq,'head_sha256':store.head}
                    try:store.close()
                    except BaseException as error:_failure(result,'STORE_CLOSE',error)
                if entered:
                    try:host.__exit__(None,None,None)
                    except BaseException as error:_failure(result,'LEASE_CLOSE',error)
    except BaseException as error:_failure(result,'SIGNALS',error)
    try:host.cancel.check()
    except BaseException as error:_failure(result,'FINAL_CANCELLATION',error)
    result['facts']['protocol_outcome_unknown']=bool(run and run.unknown)
    result['host_diagnostics']=[] if host.inventory_diagnostic is None else [host.inventory_diagnostic]
    result['cleanup']={'owners':bool(host.owners) and all(owner.close_ok for owner in host.owners),
        'job_store':bool(store and store.close_confirmed),'global_lease':host.lease_release_confirmed,
        'signal_handlers':scope.restoration_confirmed}
    if (not result['errors'] and all(result['cleanup'].values())
            and all(result['facts'][k] for k in ('snapshot_validated','service_stop_confirmed','normal_usb_reappeared'))
            and not result['facts']['protocol_outcome_unknown']):result['phase']='PROBE_COMPLETE'
    return result


def _run(prepared):
    if type(prepared) is not _Prepared:raise TypeError('Fixed probe preparation required')
    p=prepared;ops=o.m._NativeOps()
    p.channel.budget=Budget(bk4.MAX_SNAPSHOT+32768+512,seconds=120,clock=ops.clock)
    host=_ProbeHost(ops,None,firmware=p.firmware,power=p.power,
                    budget=p.channel.budget,cancel=Cancellation(),wait=True)
    return _execute(prepared,host)


class _Receipt(c._Receipt):
    def save(self,result):
        if (type(result) is not dict or result.get('schema')!=SCHEMA
                or result.get('unproven')!=dict.fromkeys(UNPROVEN,False)
                or result.get('phase') not in ('PROBE_COMPLETE','NEEDS_REVIEW')):
            raise ValueError('Separate probe result required')
        self._save_raw(encoded(result))


def probe(archive,directory,receipt,*,model,firmware,battery_percent=None,maintained_power=False,
          service_interface_only=False):
    """Authorized single attempt only. Does not authorize a subsequent capture."""
    destination=result=None;started=False;failure=None;secondary=[]
    try:
        if type(model) is not str or model!=identity.MODEL or type(firmware) is not str or firmware!='2.01':
            raise ValueError('Supported model and firmware required')
        power=_Power(battery_percent,maintained_power)
        prepared=_prepare(archive,directory,firmware=firmware,power=power,
                          service_interface_only=service_interface_only)
        destination=_Receipt(receipt,directory)
        started=True;result=_run(prepared);destination.save(result)
    except BaseException as error:failure=error
    finally:
        if destination is not None:
            try:destination.close()
            except BaseException as error:
                secondary.append(x._error_name(error))
                if failure is None:failure=error
    if failure is not None:
        error=c.CaptureFailure('PROBE_OR_DELIVERY_UNCONFIRMED' if started else 'REFUSED_BEFORE_DEVICE',
            failure,started=started,secondary=secondary)
        if result and result['errors']:
            error.secondary=(error.reason_type,)+error.secondary;error.reason_type=result['errors'][0]['reason_type']
        raise error from failure
    return result


def _summary(phase,**kwargs):
    result=c._summary(phase,**kwargs);result['schema']=CLI_SCHEMA
    result.update(complete_backup=False,program_fingerprints_verified=False,normal_identity_rechecked=False)
    return result


def main(argv=None):
    result=None;code=1
    try:
        parser=c._Parser(prog='python -m lutphoto.captureprobe',description=__doc__,allow_abbrev=False)
        for name in ('archive','directory','receipt','model','firmware'):parser.add_argument('--'+name,required=True)
        power=parser.add_mutually_exclusive_group(required=True)
        power.add_argument('--battery-percent',type=int)
        power.add_argument('--maintained-power',action='store_true',
                          help='Owner declares maintained high battery and USB power; no percentage prompt or measurement')
        parser.add_argument('--service-interface-only',action='store_true',
                            help='Stop after the first service descriptor; no service auth, snapshot or STOP; NEEDS_REVIEW')
        args=parser.parse_args(argv)
        if not sys.stdout.writable():raise OSError('Result stream not writable')
        sys.stdout.flush()
        value=probe(**vars(args));code=0 if value['phase']=='PROBE_COMPLETE' else 1
        result=_summary(value['phase'],saved=True,started=value['facts']['device_attempted'],
                        reason=value['errors'][0]['reason_type'] if value['errors'] else None)
    except c._Arguments as error:code=2;result=_summary('INVALID_ARGUMENTS',reason=x._error_name(error))
    except c.CaptureFailure as error:
        result=_summary(error.phase,started=error.started,reason=error.reason_type,secondary=error.secondary)
    except (OSError,ValueError,TypeError,KeyboardInterrupt) as error:
        result=_summary('REFUSED_BEFORE_DEVICE',reason=x._error_name(error))
    try:c._emit(result)
    except (OSError,ValueError,TypeError,KeyboardInterrupt) as error:
        failure=_summary('OUTPUT_UNCONFIRMED',saved=bool(result and result['receipt_saved']),
            started=bool(result and result['camera_session_may_have_started']),
            reason=result['reason_type'] if result and result['reason_type'] else x._error_name(error))
        try:sys.stderr.write(encoded(failure).decode());sys.stderr.flush()
        except (OSError,ValueError,TypeError,KeyboardInterrupt):pass
        return 1
    return code


if __name__=='__main__':raise SystemExit(main())
