"""Run synthetic single-slot update scenarios; no USB, firmware inputs or ARM.

Uses the real internal coordinator and protocol against a self-made SDK.
Temporary evidence is removed afterwards; stdout contains public counts only.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import tempfile

from lutphoto import jobrun, jobreceipt
from research.tests.job_sdk_fixture import Session, delivered_session

SCENARIOS = ('all','install','restore','undo_before_program','roundtrip','faults')


def run(scenario='all'):
    if scenario not in SCENARIOS:raise ValueError('Unknown synthetic scenario')
    rows = []
    with tempfile.TemporaryDirectory(prefix='a7c2-update-simulation-') as temp:
        root = Path(temp).resolve(); serial = 0
        def session(route, *, fault=None, **options):
            nonlocal serial
            serial += 1
            factory = Session if fault is not None else delivered_session
            return factory(root/str(serial),route,simulate_auth=True,fault=fault,**options)
        def finish(s, *, previous=None):
            path = s.store.path.with_suffix('.close.json')
            kwargs = {}
            if previous is not None:
                kwargs.update(previous=previous, cold_start_confirmed=True)
            result = s.execute(**kwargs)
            jobrun._exit(s.port,s.store,result)
            if not result['body_checked'] or not result['camera_exit_verified'] or s.temp or s.pending:
                raise AssertionError('Synthetic success invariant failed')
            if s.memory.data != (s.target if s.schedule.final_state == 'target' else s.source):
                raise AssertionError('Synthetic final files differ')
            count,bound = len(s.packets),s.schedule.ledger()['framed_request_bound']
            if count > bound:raise AssertionError('Synthetic request bound exceeded')
            rows.append({'route':s.schedule.route,'expected_outcome_observed':True,
                         'outcome':'simulated_body_and_exit_checked','requests':count,'request_bound':bound,
                         'worker_triggers':len(s.triggers),'payload_bytes':s.port.channel.budget.used,
                         'payload_bound':s.port.channel.budget.limit})
            return jobreceipt.ClosedJobFiles(s.store.path, path)
        for route in ('install','restore','undo_before_program'):
            if scenario in ('all',route):
                with session(route) as s:files = finish(s)
                jobreceipt.read_delivered_job(files, execution_kind='synthetic')
        if scenario in ('all','roundtrip'):
            data = maps = previous = None
            for route,boot in (('install',b'1'),('verify_target',b'2'),('restore',b'2'),('verify_source',b'3')):
                with session(route,image_mode=0 if route.startswith('verify_') else 2) as s:
                    s.boot_id = boot*8+b'-2222-3333-4444-555555555555\n'
                    if data is not None:s.memory.data,s.memory.maps = deepcopy(data),deepcopy(maps)
                    prior = previous if route.startswith('verify_') else None
                    previous = finish(s,previous=prior)
                    data,maps = deepcopy(s.memory.data),deepcopy(s.memory.maps)
                if prior is None:
                    jobreceipt.read_delivered_job(previous, execution_kind='synthetic')
                else:
                    jobreceipt.read_verification_pair(prior, previous, execution_kind='synthetic')
        if scenario in ('all','faults'):
            for name,mode in (('entry',0),('program',0),('names',0),('names',1),('settings_before',0),
                              ('settings_after',0),('program',1),('reload_before',0),('wbi',1),('reload_after',0)):
                with session('install',fault=('trigger',name,mode)) as s:
                    try:s.execute()
                    except jobrun.JobStopped as error:
                        if (s.triggers[-1] != (name,mode) or s.triggers.count((name,mode)) != 1
                                or s.controls or not error.facts['protocol_outcome_unknown']):
                            raise AssertionError('Synthetic stop invariant failed')
                        rows.append({'route':'install','fault_worker':name,'fault_mode':mode,
                                     'outcome':'stopped_without_replay_or_exit',
                                     'stage':error.facts['stage'],'requests':len(s.packets),
                                     'expected_outcome_observed':True})
                    else:raise AssertionError('Synthetic lost reply was accepted')
    return {'schema':'a7c2-synthetic-job-simulation/1','scenario':scenario,'results':rows,
            'all_expected_outcomes_observed':True,'real_camera_io':False,'real_authentication_exercised':False,
            'synthetic_auth_transcripts_exercised':True,
            'target_code_executed':False,'qemu_executed':False,'physical_cold_start_verified':False,
            'camera_installation_complete':False,'device_write_authorized':False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario',choices=SCENARIOS,default='all')
    args = parser.parse_args(argv)
    print(json.dumps(run(args.scenario),ensure_ascii=False,indent=2))
    return 0


if __name__ == '__main__':raise SystemExit(main())
