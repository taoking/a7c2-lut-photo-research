"""Internal whole single-slot job on an already authenticated owned port.

No backend construction, CLI, automatic recovery or write authorization. A
fresh pre-auth allocation is mandatory. Existing pinned workers and strict
readbacks are the only operations. New-connection checks have their own job.
"""
from dataclasses import dataclass, replace
import json
from types import SimpleNamespace

from . import slotsettings as settings, slotio, workerinvoke, workerbuild
from . import reloadstate, jobbudget, jobreceipt, captureidentity, runtimebinding
from .capturestore import Store, encoded

w = settings.w
ROUTES = ('install', 'restore', 'undo_before_program', 'verify_target', 'verify_source')
EVENT_RESERVE = 768  # Outer journal only; workers/settings keep separate stores.


@dataclass(frozen=True)
class _Schedule:
    route: str
    phase: settings._Plan
    source_files: dict
    target_files: dict
    worker_contracts: dict
    program_change: bool

    @property
    def verifying(self): return self.route.startswith('verify_')

    @property
    def entry_state(self):
        return 'target' if self.route in ('restore', 'verify_target') else 'source'

    @property
    def final_state(self):
        return 'target' if self.route in ('install', 'verify_target') else 'source'

    @property
    def entry_files(self):
        if self.route == 'undo_before_program': return self.phase.files
        return self.target_files if self.entry_state == 'target' else self.source_files

    @property
    def final_files(self):
        return self.target_files if self.final_state == 'target' else self.source_files

    def digest(self):
        # Bind all metadata, including complete property values/attributes.
        def maps(value):
            return {state: {chip: {str(key): repr(prop) for key, prop in rows.items()}
                            for chip, rows in full.items()} for state, full in value.items()}
        plan = dict(vars(self.phase)); plan['before'] = maps(plan['before']); plan['after'] = maps(plan['after'])
        return w.sha(encoded({**vars(self), 'phase': plan}))

    def ledger(self):
        files = {name: {'bytes': max(self.source_files[name]['bytes'], self.target_files[name]['bytes'])}
                 for name in self.source_files}
        plan = replace(self.phase, files=files)
        if self.verifying:
            size = sum(row['bytes'] for row in files.values())
            snapshots = sum(plan.snapshot_sizes.values()); properties = sum(plan.properties.values())
            return {'framed_request_bound': 328 + workerinvoke.request_bound('boot'),
                    'payload_bound': 2*size + 2*snapshots + 2*properties + 8*1024*1024}
        direction = 'install' if self.route == 'install' else 'restore'
        return jobbudget._ledger(plan, direction, self.program_change and self.route != 'undo_before_program')


def _schedule(policy, inputs, review, binding, route):
    if route not in ROUTES: raise ValueError('Explicit complete known route required')
    phase = {'install':'forward', 'restore':'reverse', 'undo_before_program':'reverse_before_program',
             'verify_target':'reverse', 'verify_source':'forward'}[route]
    plan = settings._plan(policy, inputs, review, binding, phase)
    if route == 'verify_source': plan = replace(plan, files={})  # Inventory is filled below.
    def inventory(ap, cp, resources):
        return {name: {'bytes':len(raw), 'sha256':w.sha(raw)}
                for name, raw in {'appFw.so':ap, 'cpapp-b.bin':cp, **resources}.items()}
    source = inventory(inputs.ap, inputs.cp, inputs.resources)
    target = inventory(review.programs['AP'], review.programs['CP'], review.resources)
    if route == 'verify_source': plan = replace(plan, files=source)
    _, program = workerbuild.program._metadata(review)
    _, names = workerbuild.names._metadata(inputs, review, binding)
    return _Schedule(route, plan, source, target, {'program':program, 'names':names}, program is not None)


def _artifacts(schedule, artifacts):
    required = {'entry'} if schedule.verifying else {'entry','settings_before','settings_after','reload_before','reload_after','wbi','names'}
    if schedule.program_change and schedule.route in ('install','restore'): required.add('program')
    if type(artifacts) is not dict or set(artifacts) != required: raise ValueError('Exact route artifact inventory required')
    for name, art in artifacts.items():
        if type(art) is not workerbuild._Built or json.loads(art.binding) != schedule.phase.binding:
            raise ValueError('Worker belongs to a different bundle')
        contract = art.check()
        kind = 'boot' if name in ('entry','reload_before','reload_after') else 'observe' if name.startswith('settings_') else name
        if art.kind != kind: raise ValueError('Worker kind differs from schedule')
        if kind in ('program','names') and contract != schedule.worker_contracts[kind]:
            raise ValueError('Worker contract differs from freshly reviewed bundle')
        if kind == 'boot':
            state = schedule.entry_state if name == 'entry' else schedule.final_state
            files = schedule.source_files if state == 'source' else schedule.target_files
            memory = schedule.source_files if schedule.entry_state == 'source' else schedule.target_files
            if (contract['slot'] != schedule.phase.slot or contract['memory_state'] != schedule.entry_state
                    or contract['disk_state'] != state or contract['memory_AP_sha256'] != memory['appFw.so']['sha256']
                    or contract['AP_sha256'] != files['appFw.so']['sha256']
                    or contract['CP_sha256'] != files['cpapp-b.bin']['sha256']):
                raise ValueError('Boot observer full-program/state binding differs')
    observations = [a for a in artifacts.values() if a.kind in ('boot','observe')]
    if len({a.check()['nonce'] for a in observations}) != len(observations) or len({a.blob for a in observations}) != len(observations):
        raise ValueError('Every observation must be independently built')
    if not schedule.verifying:
        settings._artifacts(schedule.phase, (artifacts['settings_before'],artifacts['settings_after']))
        reloadstate._pair(artifacts['reload_before'],artifacts['reload_after'],artifacts['wbi'])


class JobStopped(RuntimeError):
    def __init__(self, facts):
        self.facts = facts
        super().__init__('Whole job stopped; preserve evidence, no replay or automatic inverse')


def _execute(port, archive, schedule, store, identity, artifacts, *, previous=None, cold_start_confirmed=False,
             execution_kind=None):
    """Internal core. Caller owns auth, store closure and final exit evidence."""
    from . import jobcapacity
    facts = {'schema':'a7c2-single-slot-job/1', 'route':schedule.route, 'binding':schedule.phase.binding,
             'stage':'PREFLIGHT', 'mutation_attempted':False, 'body_checked':False,
             'protocol_outcome_unknown':False, 'camera_exit_verified':False,
             'camera_installation_complete':False, 'restore_verified':False,
             'physical_cold_start_confirmed':False, 'device_write_authorized':False,
             'evidence_closed':False}
    io = None
    def stage(name):
        facts['stage'] = name; store.event('JOB_STAGE', stage=name)
    def stop(unknown=False):
        port.channel.blocked = True
        if unknown: port.channel._poison(); port.unknown = port.owner.unknown = True
    def invoke(key, mode):
        return workerinvoke._invoke_on_port(port, artifacts[key], mode, store.path/(key+'-'+str(mode)), archive)
    def reads(files):
        nonlocal io
        io = slotio._OwnedIO(port, replace(schedule.phase, files=files), store, archive)
        settings._files(io, io.plan)
    def checkpoint(expected, roles=None, properties=True):
        nonlocal io
        io = slotio._OwnedIO(port, replace(schedule.phase, files=schedule.final_files), store, archive)
        full, chosen = settings._checkpoint(io, io.plan, identity, roles=roles, properties=properties)
        settings._compare(expected, full, complete=True)
        return full, chosen
    try:
        jobcapacity._require(port.channel, schedule)
        if getattr(port, '_whole_job_claimed', False): raise ValueError('Whole job already claimed')
        if type(store) is not Store or store.events_limit - store.seq < EVENT_RESERVE:
            raise ValueError('Whole-job journal capacity required before any I/O')
        captureidentity.require_match(schedule.phase.identity, identity)
        _artifacts(schedule, artifacts)
        if schedule.verifying:
            prior_routes = ('install',) if schedule.final_state == 'target' else ('restore','undo_before_program')
            if cold_start_confirmed is not True or type(previous) is not jobreceipt.ClosedJobFiles:
                raise ValueError('Independent prior job files and cold-start confirmation required')
            previous, prior_digest = jobreceipt._read_delivery(previous, execution_kind=execution_kind)
            facts['previous_close_sha256'] = prior_digest
            jobreceipt.require_same_port(previous['exit']['observations'].get('returned_location'), port.owner.key)
            if (previous.get('schema') != facts['schema'] or previous.get('body_checked') is not True
                    or previous.get('route') not in prior_routes
                    or previous.get('camera_exit_verified') is not True or previous.get('protocol_outcome_unknown') is not False
                    or previous.get('evidence_closed') is not True
                    or previous.get('binding') != facts['binding'] or previous.get('expected_after_boot') != schedule.final_state):
                raise ValueError('Completed prior job and actual user cold-start confirmation required')
            captureidentity.require_match(previous['identity'], identity)
        port._whole_job_claimed = True
        store.require_space(schedule.ledger()['payload_bound'] + 32*1024*1024)
        store.event('JOB_BEGIN', schedule_sha256=schedule.digest(), ledger=schedule.ledger())
        stage('ENTRY_FILES_SETTINGS')
        reads(schedule.entry_files)
        initial, roles = settings._checkpoint(io, io.plan, identity)
        settings._compare(schedule.phase.before, initial, complete=False)
        if not schedule.verifying: settings._save_safe(schedule.phase, initial)
        for value in initial.values(): runtimebinding.array_transition(value, value, schedule.phase.slot)
        stage('ENTRY_BOOT')
        entry = invoke('entry', 0)['report']
        if not entry['runtime_already_ST']: raise ValueError('Already-ST trial required')
        if schedule.verifying:
            reloadstate.compare_after_boot(previous['reload'], entry, expected_state=schedule.final_state)
            reads(schedule.final_files)
            checkpoint(initial, roles)
            facts.update(cold_start_reported_by_caller=True, boot_id_changed_and_AP_ranges_match=True)
        else:
            checkpoint(initial, roles, properties=False)
            if schedule.route == 'install':
                stage('PROGRAM_NAMES_PREFLIGHT')
                if schedule.program_change: invoke('program',0)
                invoke('names',0)
                stage('NAMES_FORWARD')
                store.event('NAMES_WRITE_INTENT'); facts['mutation_attempted'] = True
                invoke('names',1)
                io = slotio._OwnedIO(port, schedule.phase, store, archive)
                for name in schedule.target_files:
                    if name not in w.NAMES and io.file(name) != schedule.target_files[name]: raise ValueError('Target resource differs')
            stage('SETTINGS')
            child = Store(store.path/'settings', events_limit=1024)
            try:
                io = slotio._OwnedIO(port, schedule.phase, child, archive)
                # Once this phase can change persistent state, all later failures
                # remain unresolved even after complete command replies.
                facts['mutation_attempted'] |= any(v['write_required'] for v in schedule.phase.units) or schedule.phase.save_required
                settings._execute(io,schedule.phase,child,identity,
                    (artifacts['settings_before'],artifacts['settings_after']),baseline=initial,runtime_expected=entry)
                child.close()
            finally: child.close()
            if schedule.program_change and schedule.route != 'undo_before_program':
                stage('PROGRAM_WRITE'); store.event('PROGRAM_WRITE_INTENT'); facts['mutation_attempted'] = True
                invoke('program',1 if schedule.route == 'install' else 2)
            io = slotio._OwnedIO(port, replace(schedule.phase,files=schedule.final_files), store, archive)
            for name in w.NAMES:
                if io.file(name) != schedule.final_files[name]: raise ValueError('Complete program readback differs')
            if schedule.route != 'install':
                stage('NAMES_INVERSE'); store.event('NAMES_INVERSE_INTENT'); facts['mutation_attempted'] = True
                invoke('names',2)
                io = slotio._OwnedIO(port, replace(schedule.phase,files=schedule.source_files),store,archive)
                for name in schedule.source_files:
                    if name not in w.NAMES and io.file(name) != schedule.source_files[name]: raise ValueError('Source resource differs')
            expected = settings._expected(initial,schedule.phase.units,saved=True)
            checkpoint(expected,roles)
            stage('RELOAD')
            child = Store(store.path/'reload')
            def reload_invoke(art,mode,label):
                if art.kind == 'wbi': facts['mutation_attempted'] = True
                return workerinvoke._invoke_on_port(port,art,mode,child.path/label,archive)
            try:
                prepared = reloadstate._prepare(reload_invoke,stop,child,artifacts['reload_before'],
                    artifacts['reload_after'],artifacts['wbi'],expected_boot=entry)
                child.put('result.private.json',encoded(prepared)); child.close()
            finally: child.close()
            stage('FINAL_FILES_SETTINGS'); reads(schedule.final_files); checkpoint(expected,roles)
            prepared['full_files_settings_checked'] = True
            facts.update(reload=prepared,expected_after_boot=schedule.final_state)
        facts.update(body_checked=True,identity=identity,api_snapshot_roles=roles,
                     complete_files_settings_checked=True,entry_boot=entry,
                     framed_requests=port.channel.calls,payload_bytes=port.channel.budget.used)
        for name, info in tuple(store.documents.items()):
            store.verify(name, info)
        store.put('body.private.json',encoded(facts));store.event('JOB_BODY_CHECKED')
        return facts
    except BaseException as error:
        facts['body_checked'] = False
        facts['protocol_outcome_unknown'] = bool(facts['mutation_attempted'] or port.unknown or port.owner.unknown or port.channel.unknown)
        stop(facts['protocol_outcome_unknown'])
        try: store.event('JOB_STOPPED',facts=facts,error_type=type(error).__name__)
        except BaseException: pass
        raise JobStopped(facts) from error


def _exit(port, store, facts):
    """Reuse exact J1 STOP/PIPE and same-port passive return, never retry."""
    from . import captureprobe as probe
    host = port.owner.host
    if (facts.get('body_checked') is not True or facts.get('protocol_outcome_unknown') is not False
            or port.channel.blocked or port.channel.unknown or port.unknown or port.owner.unknown
            or port.stopped or host.owners[-1] is not port.owner):
        raise ValueError('Verified complete healthy body required before service exit')
    result = {'facts':{'service_authenticated':True,'service_stop_attempted':False,'snapshot_validated':True,
                      'service_stop_confirmed':False,'normal_usb_reappeared':False},
              'observations':{},'service_stop':{}}
    run = probe._Run(SimpleNamespace(channel=port.channel),host,store,result)
    run.ports = [port]
    try:
        for name, info in tuple(store.documents.items()):
            store.verify(name, info)
        run.exit()
        if not all(result['facts'][key] for key in ('service_stop_confirmed','normal_usb_reappeared')):
            raise ValueError('Service stop and passive normal return not confirmed')
        if not port.owner.close_ok: raise ValueError('Owner disposal not confirmed')
        jobreceipt.require_same_port(result['observations'].get('returned_location'), port.owner.key)
        facts['camera_exit_verified'] = True
        facts['exit'] = result
        store.put('exit.private.json',encoded(facts)); store.close()
        # The persisted pre-close receipt cannot attest to its own closure.
        # A future outer owner must record this returned fact independently.
        facts['evidence_closed'] = True
        return facts
    except BaseException:
        facts['camera_exit_verified'] = False
        facts['evidence_closed'] = False
        host.blocked = True
        raise
