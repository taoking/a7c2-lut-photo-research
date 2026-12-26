"""Offline operation ledger, not an installable budget or camera executor.

Counts include retained-trigger cleanup. Host authentication/return and time
need an outer schedule; this module never raises the existing 512-request cap.
"""
from . import settingsplan as s, slotsettings, captureprotocol, workerinvoke


def _ledger(plan,direction,program_change=True):
    if direction not in ('install','restore'):raise ValueError('Known complete operation direction required')
    rows=[]
    def add(name,requests,payload,notes):rows.append({'operation':name,'requests':requests,'payload_bound':payload,'basis':notes})
    files=sum(v['bytes'] for v in plan.files.values());snapshots=sum(plan.snapshot_sizes.values())
    properties=sum(plan.properties.values());worker=8*1024*1024
    add('complete_entry_files',140,files,'70 files, each select plus complete read')
    add('entry_settings_identity_roles',24,snapshots+properties,'two snapshots and 22 independent properties')
    bound=workerinvoke.request_bound
    add('entry_boot_model',bound('boot'),worker,'14 guards, stage/readback, trigger, two reports, cleanup precheck and report-last deletion')
    add('post_entry_observation_settings',2,snapshots,'RAM and saved preservation')
    if direction=='install':
        if program_change:add('program_preflight',bound('program'),worker,'bound mode 0 and four-file cleanup precheck')
        add('names_preflight',bound('names'),worker,'bound mode 0')
        add('names_forward',bound('names'),worker,'bound mode 1')
        add('target_resources',136,sum(v['bytes'] for n,v in plan.files.items() if n not in s.w.NAMES),'68 complete target files')
    add('settings_phase',plan.request_bound,plan.payload_bound,'two complete file rounds, ten snapshots, 22 properties at three checkpoints, two observers, per-unit actions')
    if program_change:add('program_forward' if direction=='install' else 'program_inverse',bound('program'),worker,'one bound mode 1 or 2; never retry')
    add('program_readback',4,sum(plan.files[n]['bytes'] for n in s.w.NAMES),'both complete program files')
    if direction=='restore':
        add('names_inverse',bound('names'),worker,'bound mode 2 only after source AP verified')
        add('source_resources',136,sum(v['bytes'] for n,v in plan.files.items() if n not in s.w.NAMES),'resource payload bound must cover source as well')
    add('final_settings_before_reload',24,snapshots+properties,'full settings preservation and independent reads')
    add('reload_preparation',2*bound('boot')+bound('wbi'),24*1024*1024,'two boot observations plus optional WBI, including cleanup prechecks')
    add('final_files_after_reload',140,files,'complete program/resource preservation')
    add('final_settings_after_reload',24,snapshots+properties,'RAM/saved/API preservation')
    total=sum(v['requests'] for v in rows);payload=sum(v['payload_bound'] for v in rows)
    return {'direction':direction,'operations':rows,'framed_request_bound':total,'payload_bound':payload,
            'current_request_cap':captureprotocol.MAX_REQUESTS,'fits_current_request_cap':total<=captureprotocol.MAX_REQUESTS,
            'session_entry_and_return_budgeted':False,'time_budget_seconds':None,'installable_budget':False,
            'new_connection_verification_requires_separate_plan':True,'device_operations_enabled':False}


def review_bundle(archive,bundle):
    with s.b._open_bundle(archive,bundle) as (policy,inputs,review,binding):
        plans={direction:slotsettings._plan(policy,inputs,review,binding,phase)
               for direction,phase in (('install','forward'),('restore','reverse'))}
        # Source and target resource sizes can differ. Count using the larger
        # inventory, not the direction-specific expected payload alone.
        for plan in plans.values():
            for name,raw in inputs.resources.items():
                plan.files[name]['bytes']=max(plan.files[name]['bytes'],len(raw))
        change=any(row.changes for row in review.transitions.values())
        return {'schema':'a7c2-offline-operation-budget/1',**binding,
                'routes':{direction:_ledger(plan,direction,change) for direction,plan in plans.items()},
                'existing_caps_changed':False,'whole_executor_verified':False,'device_operations_enabled':False}
