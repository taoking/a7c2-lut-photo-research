"""Whole production job through a synthetic SDK; no camera or ARM execution."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lutphoto import jobrun, jobcapacity, jobreceipt, captureprotocol as wire, slotio
from research.tests.job_sdk_fixture import Session, delivered_session


class WholeJobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='a7c2-job-simulation-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve(); self.serial = 0

    def session(self, route='install', **options):
        self.serial += 1
        s = Session(self.root/str(self.serial),route,**options)
        self.addCleanup(s.close)
        return s

    def successful(self, route='install', **options):
        self.serial += 1
        directory = self.root / str(self.serial)
        files = jobreceipt.ClosedJobFiles(directory, directory.with_suffix('.close.json'))
        with delivered_session(directory, route, **options) as s:
            allocation = s.port.channel._job_allocation; budget = s.port.channel.budget
            result = s.execute()
            self.assertTrue(result['body_checked'])
            self.assertEqual(s.memory.data, s.target if s.schedule.final_state == 'target' else s.source)
            self.assertEqual(s.memory.maps,s.schedule.phase.after)
            self.assertFalse(s.temp); self.assertFalse(s.pending)
            self.assertIs(s.port.channel._job_allocation,allocation)
            self.assertIs(s.port.channel.budget,budget)
            self.assertEqual(s.port.channel.calls,len(s.packets))
            self.assertLessEqual(s.port.channel.calls,allocation.requests)
            self.assertLessEqual(budget.used,budget.limit)
            self.assertEqual(budget.deadline,jobcapacity.SECONDS)
            self.assertLessEqual(s.store.seq,jobrun.EVENT_RESERVE)
            self.assertFalse(result['camera_exit_verified'])
            jobrun._exit(s.port,s.store,result)
            self.assertTrue(result['camera_exit_verified']); self.assertTrue(s.store.close_confirmed)
            self.assertTrue(result['evidence_closed'])
            self.assertFalse(json.loads((s.store.path/'exit.private.json').read_bytes())['evidence_closed'])
            self.assertEqual(len(s.controls),1)
            for key in ('camera_installation_complete','restore_verified','device_write_authorized'):
                self.assertFalse(result[key])
        return s,files

    def test_complete_install_restore_and_known_before_program_inverse_exact_maxima(self):
        for route,count in (('install',1576),('restore',1432),('undo_before_program',1360)):
            with self.subTest(route=route):
                s,_ = self.successful(route)
                self.assertEqual(len(s.packets),count)
                self.assertEqual(s.port.channel.request_capacity(),count)
                triggers = s.triggers
                if route == 'install':
                    self.assertLess(triggers.index(('names',1)),triggers.index(('settings_before',0)))
                    self.assertLess(triggers.index(('settings_after',0)),triggers.index(('program',1)))
                elif route == 'restore':
                    self.assertLess(triggers.index(('settings_after',0)),triggers.index(('program',2)))
                    self.assertLess(triggers.index(('program',2)),triggers.index(('names',2)))
                else:self.assertFalse(any(name == 'program' for name,_ in triggers))
                self.assertEqual(triggers[-3:],[('reload_before',0),('wbi',1),('reload_after',0)])
        self.assertEqual(wire.MAX_REQUESTS,512)

    def test_optional_no_program_no_settings_wbi_and_unlinked_trigger_branches(self):
        for route in ('install','restore','undo_before_program'):
            with self.subTest(route=route):
                s,_ = self.successful(route,program_change=False,changes=0,image_mode=0,retained=False)
                self.assertFalse(any(name in ('program','wbi') for name,_ in s.triggers))
                self.assertFalse(any(row[0] in ('write','save') for row in s.memory.trace))
                self.assertLess(len(s.packets),s.schedule.ledger()['framed_request_bound'])

    def test_new_connection_checks_both_directions_with_full_files_and_settings(self):
        for route,verify in (('install','verify_target'),('restore','verify_source'),
                             ('undo_before_program','verify_source')):
            with self.subTest(route=route):
                old,previous = self.successful(route)
                s = self.session(verify,image_mode=0)
                s.boot_id = b'99999999-2222-3333-4444-555555555555\n'
                result = s.execute(previous=previous,cold_start_confirmed=True)
                self.assertTrue(result['boot_id_changed_and_AP_ranges_match'])
                self.assertTrue(result['cold_start_reported_by_caller'])
                self.assertFalse(result['physical_cold_start_confirmed'])
                self.assertEqual(len(s.packets),398)
                self.assertEqual(s.triggers,[('entry',0)])
                self.assertIsNot(s.port.owner.device,old.port.owner.device)
                jobrun._exit(s.port,s.store,result)
                self.assertTrue(result['camera_exit_verified'])
                self.assertFalse(result['camera_installation_complete'])

    def test_invalid_previous_receipt_or_no_physical_confirmation_blocks_before_io(self):
        _,previous = self.successful()
        _,wrong_route = self.successful('restore')
        copied_result = jobreceipt.read_closed_job(previous.directory, previous.receipt)
        mixed = replace(previous, receipt=wrong_route.receipt)
        for prior,confirm in ((previous,False),(copied_result,True),(wrong_route,True),(mixed,True)):
            s = self.session('verify_target')
            with self.assertRaises(jobrun.JobStopped):s.execute(previous=prior,cold_start_confirmed=confirm)
            self.assertFalse(s.packets); self.assertFalse(s.controls)

    def test_changed_bus_or_port_path_rejected_before_first_request(self):
        _, previous = self.successful()
        for changed in ({'bus': 2}, {'ports': (3, 2)}):
            s = self.session('verify_target')
            s.owner.key = replace(s.owner.key, **changed)
            with self.assertRaises(jobrun.JobStopped) as stopped:
                s.execute(previous=previous, cold_start_confirmed=True)
            self.assertIn('locations differ', str(stopped.exception.__cause__))
            self.assertFalse(s.packets)
            self.assertFalse(s.controls)

    def test_missing_or_mismatched_passive_return_cannot_certify_exit(self):
        for returned in ({}, {'pid': 0x0e8a, 'bus': 1, 'ports': [7], 'address': 5}):
            s = self.session()
            result = s.execute()
            with patch.object(s.host, 'normal_return', return_value=returned), self.assertRaises(ValueError):
                jobrun._exit(s.port, s.store, result)
            self.assertFalse(result['camera_exit_verified'])
            self.assertFalse((s.store.path / 'exit.private.json').exists())
            self.assertEqual(len(s.controls), 1)

    def test_unchanged_boot_or_wrong_disk_never_becomes_verified(self):
        _,previous = self.successful()
        for wrong_disk in (False,True):
            s = self.session('verify_target',image_mode=0)
            if wrong_disk:
                s.boot_id = b'99999999-2222-3333-4444-555555555555\n'
                s.memory.data['appFw.so'] = s.source['appFw.so']
            with self.assertRaises(jobrun.JobStopped):s.execute(previous=previous,cold_start_confirmed=True)
            self.assertFalse(s.controls)

    def test_all_worker_trigger_failures_stop_without_replay_inverse_or_exit(self):
        cases = [('entry',0),('program',0),('names',0),('names',1),('settings_before',0),
                 ('settings_after',0),('program',1),('reload_before',0),('wbi',1),('reload_after',0)]
        for name,mode in cases:
            with self.subTest(name=name,mode=mode):
                s = self.session(fault=('trigger',name,mode))
                with self.assertRaises(jobrun.JobStopped) as caught:s.execute()
                self.assertEqual(s.triggers[-1],(name,mode))
                self.assertEqual(s.triggers.count((name,mode)),1)
                self.assertTrue(caught.exception.facts['protocol_outcome_unknown'])
                count = len(s.packets)
                with self.assertRaises(jobrun.JobStopped):s.execute()
                with self.assertRaises(ValueError):jobrun._exit(s.port,s.store,caught.exception.facts)
                self.assertEqual(len(s.packets),count); self.assertFalse(s.controls)
                self.assertIn('libJit.so',s.temp)

    def test_settings_save_and_cleanup_failure_keep_evidence_and_stop(self):
        for fault in ('setting-write','save','cleanup'):
            s = self.session(fault=fault)
            with self.assertRaises(jobrun.JobStopped) as caught:s.execute()
            self.assertTrue(caught.exception.facts['protocol_outcome_unknown'])
            self.assertFalse(s.controls)
            if fault == 'cleanup':self.assertIn('a7c2.runtime.result',s.temp)
            else:self.assertFalse(any(name == 'program' and mode == 1 for name,mode in s.triggers))

    def test_entry_hash_artifact_and_small_journal_reject_before_mutation(self):
        for fault in ('file','artifact','journal'):
            s = self.session()
            if fault == 'file':s.memory.data['appFw.so'] = b'B'*4096
            elif fault == 'artifact':s.arts['entry'] = s.arts['reload_before']
            else:s.store.events_limit = 512
            with self.assertRaises(jobrun.JobStopped) as caught:s.execute()
            self.assertFalse(caught.exception.facts['mutation_attempted'])
            self.assertFalse(s.triggers); self.assertFalse(s.controls)
            if fault != 'file':self.assertFalse(s.packets)

    def test_host_journal_failure_precedes_next_write_and_final_evidence_is_rechecked(self):
        for event in ('NAMES_WRITE_INTENT','JOB_BODY_CHECKED'):
            s = self.session(); original = s.store.event
            def fail(name, **details):
                if name == event:raise OSError('synthetic fsync failure')
                return original(name,**details)
            with patch.object(s.store,'event',side_effect=fail),self.assertRaises(jobrun.JobStopped) as caught:s.execute()
            self.assertFalse(s.controls)
            if event == 'NAMES_WRITE_INTENT':self.assertNotIn(('names',1),s.triggers)
            else:self.assertTrue(caught.exception.facts['protocol_outcome_unknown'])
        s = self.session(); original = s.store.verify
        def corrupt(name, info):
            if s.triggers and s.triggers[-1] == ('reload_after',0) and name == 'evidence/read-0001.bin':
                raise ValueError('synthetic earlier evidence corruption')
            return original(name,info)
        with patch.object(s.store,'verify',side_effect=corrupt),self.assertRaises(jobrun.JobStopped):s.execute()
        self.assertFalse(s.controls)

    def test_exact_pipe_exit_and_no_exit_retry_after_unknown_or_return_failure(self):
        s = self.session(fault='stop-pipe'); result = s.execute()
        jobrun._exit(s.port,s.store,result)
        self.assertTrue(result['camera_exit_verified'])
        self.assertEqual(result['exit']['service_stop']['confirmation'],'NORMAL_RETURN')
        for fault in ('stop-timeout','return'):
            s = self.session(fault=fault); result = s.execute()
            with self.assertRaises((TimeoutError,ValueError)):jobrun._exit(s.port,s.store,result)
            self.assertFalse(result['camera_exit_verified']); self.assertTrue(s.host.blocked)
            with self.assertRaises(ValueError):jobrun._exit(s.port,s.store,result)
            self.assertEqual(len(s.controls),1)

    def test_allocation_cannot_promote_reuse_or_switch_schedules(self):
        for field,value in (('calls',1),('feeds',1),('sequence',2),('exit_claimed',True)):
            s = self.session(); setattr(s.port.channel,field,value)
            with self.assertRaises(ValueError):jobcapacity._require(s.port.channel,s.schedule)
        s = self.session()
        with self.assertRaises(ValueError):jobcapacity._require(s.port.channel,replace(s.schedule,route='restore'))
        del s.port.channel._job_allocation
        self.assertEqual(s.port.channel.request_capacity(),512)
        with self.assertRaises(jobrun.JobStopped):s.execute()
        self.assertFalse(s.packets)

    def test_deadline_reserve_caps_sdk_timeout_without_renewal(self):
        s = self.session(); channel = s.port.channel
        s.now = jobcapacity.SECONDS-jobcapacity.EXIT_RESERVE
        with self.assertRaises(jobrun.JobStopped):s.execute()
        self.assertFalse(s.packets)
        s = self.session(); io = slotio._OwnedIO(s.port,s.schedule.phase,s.store,'synthetic-only')
        s.now = jobcapacity.SECONDS-jobcapacity.EXIT_RESERVE-0.5
        timeouts = []; original = s.host.ops.write
        def record(*args):timeouts.append(args[-1]); return original(*args)
        with patch.object(s.host.ops,'write',side_effect=record):
            self.assertEqual(io.file('appFw.so'),s.schedule.source_files['appFw.so'])
        self.assertEqual(timeouts,[500,500])
        self.assertEqual(s.port.channel.budget.deadline,jobcapacity.SECONDS)

    def test_simulator_roundtrip_carries_synthetic_disk_and_settings_between_sessions(self):
        from research.simulate_job import run
        result = run('roundtrip')
        self.assertEqual([r['requests'] for r in result['results']],[1576,398,1432,398])
        self.assertTrue(result['all_expected_outcomes_observed'])
        for key in ('real_camera_io','real_authentication_exercised','target_code_executed',
                    'qemu_executed','physical_cold_start_verified','camera_installation_complete'):
            self.assertFalse(result[key])

    def test_inverse_trigger_failures_never_advance_to_later_stage(self):
        for route,name in (('restore','program'),('restore','names'),('undo_before_program','names')):
            s = self.session(route,fault=('trigger',name,2))
            with self.assertRaises(jobrun.JobStopped):s.execute()
            self.assertEqual(s.triggers[-1],(name,2))
            self.assertFalse(s.controls)

    def test_evidence_close_failure_does_not_certify_exit(self):
        s = self.session(); result = s.execute(); close = s.store.close
        def fail():
            close()
            raise OSError('synthetic evidence close failure')
        with patch.object(s.store,'close',side_effect=fail),self.assertRaises(OSError):
            jobrun._exit(s.port,s.store,result)
        self.assertFalse(result['camera_exit_verified'])
        self.assertFalse(result['evidence_closed'])
        self.assertTrue(s.host.blocked)
        self.assertEqual(len(s.controls),1)


if __name__ == '__main__':unittest.main()
