"""Fixed 74-material service-first capture; no writes, modules or retries.

Reuses the J2-owned host/auth/exit and existing bounded Senser/file core.
QAQLeonard/ma1co/ajalt provenance: ACKNOWLEDGEMENTS.md. Import/help do not
construct a native backend. This new contract is not a legacy capture receipt.
"""
from dataclasses import dataclass
import secrets
import sys

from . import captureprobe as p, captureprotocol as wire, capturescope, captureidentity
from . import captureinspect as materials, customcontracts as contracts
from .capturestore import Budget, Store, Sink, encoded
from .capturecontrol import Cancellation
from .capturesignals import SignalCancellation

SCHEMA='a7c2-service-capture-result/2'
CLI_SCHEMA='a7c2-service-capture-cli-result/2'
PROFILE='j1-fixed-reads-version-0-or-3-v1'
SECONDS=1200
EVENTS_LIMIT=2048
UNPROVEN=('normal_identity_rechecked','chip_roles_verified','outer_wrapper_verified',
          'snapshot_freshness_verified','atomic_capture_verified','independent_media_verified','restore_verified',
          'write_plan_enabled','resume_allowed')
FACTS=('device_attempted','normal_authenticated','service_authenticated','snapshot_validated',
       'program_fingerprints_verified','materials_validated','service_stop_attempted',
       'service_stop_confirmed','normal_usb_reappeared','protocol_outcome_unknown')


class _Channel(wire.OfflineChannel):
    """Fixed read scope only; activate after exact J1 service authentication.

    Pinned Senser treats version as a shared response header, not an opcode
    or firmware selector. J2 observed 3 on RAM. Other fixed request families
    accept only 0/3 as a reviewed, hardware-unverified extension; no wildcard.
    All pfunc/sequence/flags/status/length/byte/request checks remain inherited.
    """
    def __init__(self,archive):
        super().__init__(archive,resources=True,guards=True)
        self.profile_enabled=False;self.response_versions=set()

    def begin(self,name,sink=None):
        self.response_versions=set()
        return super().begin(name,sink)

    def _header_version_allowed(self,version):
        accepted=version==0 or (self.profile_enabled is True and version==3
                               and self.name in self.requests and self.spec.pfunc in (0x10,0x40))
        if accepted:self.response_versions.add(version)
        return accepted


@dataclass(frozen=True)
class _Prepared:
    directory: object
    firmware: str
    power: object
    policy: object
    channel: object
    keys: object


def _prepare(archive,directory,*,firmware,power):
    if type(firmware) is not str or firmware!='2.01' or type(power) is not p._Power:
        raise ValueError('Explicit supported full-capture declarations required')
    checked=p.x.capturepreflight.inspect(archive,directory,resources=True)
    if checked['phase']!='OFFLINE_PREFLIGHT_CHECKED' or not checked['environment']['administrator_context_present']:
        raise ValueError('Local prerequisites incomplete')
    policy=p.o.programidentity._load_policy(archive)
    channel=_Channel(archive)
    if channel.guard_names!=materials.GUARDS:raise ValueError('Fixed guard inventory differs')
    _,keys=p.a._keys(archive)
    return _Prepared(directory,firmware,power,policy,channel,keys)


def request_plan(guards):
    def pair(name):return ['select:'+name,'read:'+name]
    guard=[op for name in guards for op in pair(name)]
    programs=pair('appFw.so')+pair('cpapp-b.bin')
    resources=[op for name in contracts.RESOURCE_FILES for op in pair(name)]
    return ['ram','hasp',*guard,*programs,'saved',*resources,*programs,*resources,'ram','saved',*guard]


class _Run(p._Run):
    def __init__(self,*args):
        super().__init__(*args)
        self.files=self.result['files'];self.scopes={};self.request_name=None
        self.stock,=(s for s in self.prepared.policy.sources if s.kind=='stock')

    def wire(self,name,sink=None):
        self.stage='READ_MATERIAL';self.request_name=name
        self.host.check();self.event('READ_INTENT',request=name)
        value=self.ports[-1].exchange(name,sink)
        self.host.check();details={key:value[key] for key in ('payload','frames','guard_absent') if key in value}
        self.event('READ_ACK',request=name,result=details,versions=sorted(self.channel.response_versions))
        return value

    def receive(self,name,relative=None,expected=None):
        operation=name if name in ('ram','saved','hasp') else 'read:'+name
        if operation.startswith('read:'):self.wire('select:'+name)
        spec=self.channel.requests[operation]
        sink=Sink(spec.limit,exact=spec.exact,budget=self.channel.budget,
                  store=self.store if relative is not None else None,relative=relative)
        try:info=self.wire(operation,sink)['payload']
        finally:sink.close()
        if relative is not None:
            self.files[relative]=info;self.event('MATERIAL_SAVED',file=relative,info=info)
        if expected is not None and info!=expected:raise ValueError('Complete content differs from fixed expectation')
        return info

    def guards(self):
        for name in self.channel.guard_names:
            self.wire('select:'+name)
            sink=Sink(4096,budget=self.channel.budget)
            try:
                if self.wire('read:'+name,sink)['guard_absent'] is not True:
                    raise ValueError('Existing temporary state; preserve without cleanup')
            finally:sink.close()
        self.event('GUARD_ABSENCE_CHECKED',count=len(self.channel.guard_names))

    def snapshot(self,name,relative,*,end=False):
        info=self.receive(name,relative);self.stage='CHECK_SNAPSHOT'
        raw=self.store.read(relative,info)
        observed=captureidentity.from_snapshot(raw,model=self.result['observations']['usb_model'])
        initial=self.result['observations']['service_identity']
        if initial is None:
            if name!='ram' or end:raise ValueError('Initial RAM identity required')
            self.result['observations']['service_identity']=observed
            self.result['facts']['snapshot_validated']=True
        else:captureidentity.require_match(observed,initial)
        scope=capturescope.inspect(raw)
        if end and scope['positional_sha256']!=self.scopes[name]:raise ValueError('Scoped settings changed')
        self.scopes[name]=scope['positional_sha256']
        self.result['snapshots'][relative]=scope
        self.event('SNAPSHOT_CHECKED',file=relative,identity_matched=True,scope=scope)

    def body(self):
        owner,model=self.action('NORMAL_MODEL',self.host.normal)
        self.result['observations']['usb_model']=model
        self.result['observations']['initial_location']=p._location(owner.key)
        self.authenticate(owner,'NORMAL')
        self.action('NORMAL_DEPART',lambda:self.host.departing(owner))
        owner=self.action('SERVICE_ARRIVAL',self.host.service)
        if owner.profile!=p.J1_SERVICE_PROFILE:raise ValueError('J3 requires the exact observed service layout')
        port,self.service=self.authenticate(owner,'SERVICE')
        self.channel.profile_enabled=True
        self.snapshot('ram',materials.CORE[2])
        self.receive('hasp');self.guards()
        for name,size,digest in (('appFw.so',self.stock.ap_bytes,self.stock.ap_sha),
                                 ('cpapp-b.bin',self.stock.cp_bytes,self.stock.cp_sha)):
            self.receive(name,'source/'+name,{'bytes':size,'sha256':digest})
        self.result['facts']['program_fingerprints_verified']=True
        self.event('PROGRAM_PAIR_MATCHED',kind='stock')
        self.snapshot('saved',materials.CORE[3])
        count=None
        for name in contracts.RESOURCE_FILES:
            relative='resources/'+name;info=self.receive(name,relative)
            self.stage='CHECK_RESOURCE'
            layout=contracts.decode_resource(self.store.read(relative,info))['count']
            if count is not None and layout!=count:raise ValueError('Mixed resource layouts')
            count=layout
        for name in ('appFw.so','cpapp-b.bin'):
            self.receive(name,expected=self.files['source/'+name])
        for name in contracts.RESOURCE_FILES:self.receive(name,expected=self.files['resources/'+name])
        self.snapshot('ram',materials.CORE[4],end=True)
        self.snapshot('saved',materials.CORE[5],end=True)
        self.guards()
        if len(self.files)!=74 or self.channel.calls!=len(request_plan(self.channel.guard_names)):
            raise ValueError('Complete fixed material scope required')
        self.result['facts']['materials_validated']=True
        self.event('MATERIALS_VALIDATED',count=74,requests=self.channel.calls)

    def material_failure(self):
        if self.stage!='READ_MATERIAL' or not self.ports:return None
        ch=self.channel;port=self.ports[-1]
        return {'request':self.request_name,'exchange_step':getattr(port,'exchange_step',None),
                'validation':ch.validation,'requests':ch.calls,'frames':getattr(ch,'frames',0),
                'expected_pfunc':ch.requests[self.request_name].pfunc,'expected_sequence':ch.header_sequence_expected,
                'header':None if ch.last_header is None else dict(zip(
                    ('size','pfunc','sequence','version','micon','offset','response'),ch.last_header)),
                'transport':None if port.io_observation is None else port.io_observation.copy()}


def _result(prepared):
    return {'schema':SCHEMA,'private_report':True,'job_id':secrets.token_hex(16),
        'source':{'commit':prepared.policy.commit,'archive_sha256':prepared.policy.archive_sha},
        'operation_mode':'full-74','response_profile':PROFILE,
        'declared':{'model':captureidentity.MODEL,'firmware':prepared.firmware,'power':prepared.power.report()},
        'normal_start':{'policy':'normal-start-pipe-32-v1','control_status':'NOT_ATTEMPTED','boundary':None},
        'service_start':{'policy':'j1-layout-service-start-pipe-32-v1','control_status':'NOT_ATTEMPTED','boundary':None},
        'service_stop':{'policy':'j1-snapshot-stop-pipe-return-v1','control_status':'NOT_ATTEMPTED','boundary':None,'confirmation':None},
        'phase':'NEEDS_REVIEW','files':{},'snapshots':{},'journal':None,'last_host_operation':None,'host_diagnostics':[],
        'observations':dict.fromkeys(('usb_model','service_identity','initial_location','returned_location')),
        'facts':dict.fromkeys(FACTS,False),'unproven':dict.fromkeys(UNPROVEN,False),
        'cleanup':dict.fromkeys(('owners','job_store','global_lease','signal_handlers'),False),'errors':[]}


def _execute(prepared,host):
    if (type(prepared) is not _Prepared or type(host) is not p._ProbeHost or type(host.ops) is not p.o.m._NativeOps
            or type(prepared.channel) is not _Channel or host.used or host.event is not None or host.owners
            or not host.wait_enabled or host.budget is not prepared.channel.budget
            or host.power is not prepared.power or host.firmware_declared!=prepared.firmware
            or prepared.channel.calls or prepared.channel.profile_enabled is not False):
        raise TypeError('Fresh fixed full-capture assembly required')
    result=_result(prepared);scope=SignalCancellation(host.cancel);store=run=None;entered=False
    try:
        with scope:
            try:
                host.__enter__();entered=True
                store=Store(prepared.directory,events_limit=EVENTS_LIMIT)
                run=_Run(prepared,host,store,result);host.event=run.event
                stock=run.stock
                store.require_space(stock.ap_bytes+stock.cp_bytes+4*p.bk4.MAX_SNAPSHOT
                    +68*contracts.MAX_RESOURCE+EVENTS_LIMIT*16384+131072)
                run.event('SERVICE_CAPTURE_CONTEXT',job_id=result['job_id'],source=result['source'],
                          declared=result['declared'],response_profile=PROFILE)
                try:
                    result['facts']['device_attempted']=True;run.body()
                except BaseException as error:p._failure(result,run.stage,error,
                    authentication=run.authentication_failure(),material=run.material_failure())
                try:run.exit()
                except BaseException as error:p._failure(result,run.stage,error)
            except BaseException as error:p._failure(result,'SETUP',error)
            finally:
                if run is not None and run.unknown:host.blocked=True
                for owner in reversed(host.owners):
                    try:owner.close()
                    except BaseException as error:p._failure(result,'OWNER_CLOSE',error)
                if store is not None:
                    result['journal']={'records':store.seq,'head_sha256':store.head}
                    try:store.close()
                    except BaseException as error:p._failure(result,'STORE_CLOSE',error)
                if entered:
                    try:host.__exit__(None,None,None)
                    except BaseException as error:p._failure(result,'LEASE_CLOSE',error)
    except BaseException as error:p._failure(result,'SIGNALS',error)
    try:host.cancel.check()
    except BaseException as error:p._failure(result,'FINAL_CANCELLATION',error)
    result['facts']['protocol_outcome_unknown']=bool(run and run.unknown)
    result['host_diagnostics']=[] if host.inventory_diagnostic is None else [host.inventory_diagnostic]
    result['cleanup']={'owners':bool(host.owners) and all(owner.close_ok for owner in host.owners),
        'job_store':bool(store and store.close_confirmed),'global_lease':host.lease_release_confirmed,
        'signal_handlers':scope.restoration_confirmed}
    if (not result['errors'] and all(result['cleanup'].values())
            and all(v is (k!='protocol_outcome_unknown') for k,v in result['facts'].items())):
        result['phase']='CAPTURE_COMPLETE'
    return result


def _run(prepared):
    if type(prepared) is not _Prepared:raise TypeError('Fixed full preparation required')
    ops=p.o.m._NativeOps();channel=prepared.channel
    channel.budget=Budget(channel.budget.limit+p.o.p.AUTH_ALLOWANCE+512,seconds=SECONDS,clock=ops.clock)
    host=p._ProbeHost(ops,None,firmware=prepared.firmware,power=prepared.power,
                      budget=channel.budget,cancel=Cancellation(),wait=True)
    return _execute(prepared,host)


class _Receipt(p.c._Receipt):
    def save(self,result):
        if (type(result) is not dict or result.get('schema')!=SCHEMA
                or result.get('unproven')!=dict.fromkeys(UNPROVEN,False)
                or result.get('phase') not in ('CAPTURE_COMPLETE','NEEDS_REVIEW')):
            raise ValueError('Separate service capture result required')
        self._save_raw(encoded(result))


def capture(archive,directory,receipt,*,model,firmware,battery_percent=None,maintained_power=False):
    destination=result=None;started=False;failure=None;secondary=[]
    try:
        if type(model) is not str or model!=captureidentity.MODEL:raise ValueError('Supported model required')
        prepared=_prepare(archive,directory,firmware=firmware,power=p._Power(battery_percent,maintained_power))
        destination=_Receipt(receipt,directory)
        started=True;result=_run(prepared);destination.save(result)
    except BaseException as error:failure=error
    finally:
        if destination is not None:
            try:destination.close()
            except BaseException as error:
                secondary.append(p.x._error_name(error))
                if failure is None:failure=error
    if failure is not None:
        error=p.c.CaptureFailure('CAPTURE_OR_DELIVERY_UNCONFIRMED' if started else 'REFUSED_BEFORE_DEVICE',
            failure,started=started,secondary=secondary)
        if result and result['errors']:
            error.secondary=(error.reason_type,)+error.secondary;error.reason_type=result['errors'][0]['reason_type']
        raise error from failure
    return result


def _summary(phase,**kwargs):
    result=p.c._summary(phase,**kwargs);result['schema']=CLI_SCHEMA
    result.update(complete_backup=False,normal_identity_rechecked=False,
                  program_fingerprints_verified=phase=='CAPTURE_COMPLETE')
    return result


def main(argv=None):
    result=None;code=1
    try:
        parser=p.c._Parser(prog='python -m lutphoto.capturefull',description=__doc__,allow_abbrev=False)
        for name in ('archive','directory','receipt','model','firmware'):parser.add_argument('--'+name,required=True)
        power=parser.add_mutually_exclusive_group(required=True)
        power.add_argument('--battery-percent',type=int);power.add_argument('--maintained-power',action='store_true')
        args=parser.parse_args(argv)
        if not sys.stdout.writable():raise OSError('Result stream not writable')
        sys.stdout.flush();value=capture(**vars(args));code=0 if value['phase']=='CAPTURE_COMPLETE' else 1
        result=_summary(value['phase'],saved=True,started=value['facts']['device_attempted'],
                        reason=value['errors'][0]['reason_type'] if value['errors'] else None)
    except p.c._Arguments as error:code=2;result=_summary('INVALID_ARGUMENTS',reason=p.x._error_name(error))
    except p.c.CaptureFailure as error:
        result=_summary(error.phase,started=error.started,reason=error.reason_type,secondary=error.secondary)
    except (OSError,ValueError,TypeError,KeyboardInterrupt) as error:
        result=_summary('REFUSED_BEFORE_DEVICE',reason=p.x._error_name(error))
    try:p.c._emit(result)
    except (OSError,ValueError,TypeError,KeyboardInterrupt) as error:
        failure=_summary('OUTPUT_UNCONFIRMED',saved=bool(result and result['receipt_saved']),
            started=bool(result and result['camera_session_may_have_started']),
            reason=result['reason_type'] if result and result['reason_type'] else p.x._error_name(error))
        try:sys.stderr.write(encoded(failure).decode());sys.stderr.flush()
        except (OSError,ValueError,TypeError,KeyboardInterrupt):pass
        return 1
    return code


if __name__=='__main__':raise SystemExit(main())
