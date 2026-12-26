"""Service-first 74-file flow on existing fake SDK/OS only, never USB."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch

from lutphoto import capturefull as f, captureevidence, capturescope
from research.tests import test_captureprobe as probe, native_sdk_fixture as sdk
from research.tests.test_ram_version import version3_reads
from research.tests.test_captureidentity import snapshot_with_serial


class FullTests(unittest.TestCase):
    def setUp(self):
        self.p=probe.ProbeTests(methodName='runTest');self.p.setUp();self.addCleanup(self.p.doCleanups)
        self.files=self.p.files|{'resources/'+n:f.contracts.synthetic_resource(False) for n in f.contracts.RESOURCE_FILES}

    def world(self,**kw):
        kw.setdefault('files',self.files)
        world=self.p.world(**kw);world.system.service_device.descriptor=f.p.J1_SERVICE_PROFILE
        return world

    @contextlib.contextmanager
    def bound(self,world):
        prepare=f._prepare
        def prepared(*args,**kwargs):
            value=prepare(*args,**kwargs);world.system.service_device._requests=value.channel.requests
            return value
        with self.p.bound(world),patch.object(f,'_prepare',side_effect=prepared):yield

    def args(self,name='full'):
        args=self.p.args(name);args.pop('battery_percent');args['maintained_power']=True
        return args

    def call(self,world,name='full'):
        args=self.args(name)
        with self.bound(world):value=f.capture(**args)
        self.assertEqual(value,json.loads(args['receipt'].read_bytes()))
        return value,args

    def test_complete_74_files_with_same_service_and_no_msc_identity_queries(self):
        world=self.world();value,args=self.call(world)
        self.assertEqual(value['phase'],'CAPTURE_COMPLETE',value['errors'])
        self.assertEqual(len(value['files']),74);self.assertEqual(len(value['snapshots']),4)
        self.assertTrue(value['facts']['materials_validated']);self.assertTrue(value['facts']['program_fingerprints_verified'])
        self.assertEqual(world.system.peer.trace,['wire:'+n for n in f.request_plan(f.materials.GUARDS)])
        self.assertEqual(world.system.counts['dispose'],2);self.assertEqual([h.used for h in world.system.handles],[0,0,0])
        self.assertFalse(world.system.acquired);self.assertTrue(all(value['cleanup'].values()))
        self.assertTrue(all(v is False for v in value['unproven'].values()))
        self.assertFalse(captureevidence.valid_receipt(value))
        self.assertEqual(value['declared']['power']['battery_percent'],None)

    def test_version3_for_fixed_request_families_and_precise_start_stop_pipe(self):
        world=self.world(normal_options={'faults':{('control',1):sdk.USBError(32,-9)}},
                         service_options={'faults':{('control',1):sdk.USBError(32,-9),('control',2):sdk.USBError(32,-9)}})
        with version3_reads():value,args=self.call(world)
        self.assertEqual(value['phase'],'CAPTURE_COMPLETE',value['errors'])
        self.assertEqual(value['service_stop']['confirmation'],'NORMAL_RETURN')
        self.assertEqual(world.system.service_device.counts['control'],2)

    def test_bad_full_program_fingerprint_stops_before_saved_or_resources(self):
        world=self.world(files=self.files|{'appFw.so':bytes(len(self.files['appFw.so']))})
        value,args=self.call(world)
        self.assertEqual(value['phase'],'NEEDS_REVIEW');self.assertFalse(value['facts']['program_fingerprints_verified'])
        self.assertEqual(len(value['files']),2);self.assertTrue(value['facts']['service_stop_confirmed'])
        self.assertNotIn('wire:saved',world.system.peer.trace)
        self.assertNotIn('wire:select:cpapp-b.bin',world.system.peer.trace)

    def test_all_four_snapshot_identities_and_scopes_must_match(self):
        wrong=snapshot_with_serial(self.files['saved'],b'\x04\x03\x02\x01')
        for end in (False,True):
            opts={'changes':{'saved':wrong}} if end else {'files':self.files|{'saved':wrong}}
            world=self.world(**opts);value,args=self.call(world,'identity'+str(end))
            self.assertEqual(value['phase'],'NEEDS_REVIEW');self.assertFalse(value['facts']['materials_validated'])
            self.assertTrue(value['facts']['service_stop_confirmed'])
            self.assertEqual(value['errors'][0]['stage'],'CHECK_SNAPSHOT')

    def test_changed_program_reread_is_not_a_complete_backup(self):
        world=self.world(changes={'cpapp-b.bin':bytes(len(self.files['cpapp-b.bin']))})
        value,args=self.call(world)
        self.assertEqual(value['phase'],'NEEDS_REVIEW');self.assertFalse(value['facts']['materials_validated'])
        self.assertTrue(value['facts']['program_fingerprints_verified']);self.assertEqual(len(value['files']),72)

    def test_complete_shared_telemetry_scope_and_unmasked_change_stop(self):
        from research.tests.test_scope_telemetry_alias import fixture, change
        from research.tests.test_capturescope import pointer
        import struct
        before=fixture();at=struct.unpack_from('<I',before,pointer(before,0x02cf0b6c))[0]&0xffffff
        for offset,phase in ((16,'CAPTURE_COMPLETE'),(20,'NEEDS_REVIEW')):
            after=change(before,at+offset)
            world=self.world(files=self.files|{'ram':before,'saved':before},changes={'ram':after,'saved':after})
            value,args=self.call(world,'alias'+str(offset))
            self.assertEqual(value['phase'],phase,value['errors'])
            self.assertTrue(value['facts']['service_stop_confirmed'])
            self.assertEqual(len(value['files']),74 if phase=='CAPTURE_COMPLETE' else 73)

    def test_unknown_first_read_preserves_partial_file_without_stop(self):
        world=self.world(service_options={'faults':{('read',8):TimeoutError('private text')}})
        value,args=self.call(world)
        self.assertEqual(value['phase'],'NEEDS_REVIEW');self.assertTrue(value['facts']['protocol_outcome_unknown'])
        self.assertFalse(value['facts']['service_stop_attempted']);self.assertEqual(value['files'],{})
        error=value['errors'][0]
        self.assertEqual(error['material']['request'],'ram');self.assertEqual(error['stage'],'READ_MATERIAL')
        self.assertNotIn('private text',json.dumps(value))

    def test_unreviewed_header_stays_unknown_and_records_bounded_fields(self):
        world=self.world()
        with version3_reads(4):value,args=self.call(world)
        self.assertEqual(value['errors'][0]['material']['header']['version'],4)
        self.assertTrue(value['facts']['protocol_outcome_unknown']);self.assertFalse(value['facts']['service_stop_attempted'])

    def test_nonexact_layout_refused_before_service_auth_and_materials(self):
        world=self.world();world.system.service_device.descriptor=(0x054c,0x0336,0,0,255,0,0,((129,2),(2,2)))
        value,args=self.call(world)
        self.assertEqual(value['phase'],'NEEDS_REVIEW');self.assertFalse(value['facts']['service_authenticated'])
        self.assertEqual(world.system.peer.trace,[])

    def test_cli_success_private_values_absent_and_replay_refused(self):
        world=self.world();args=self.args();argv=[]
        for key,value in args.items():
            argv.append('--'+key.replace('_','-'))
            if value is not True:argv.append(str(value))
        stream=io.StringIO()
        with self.bound(world),contextlib.redirect_stdout(stream):code=f.main(argv)
        self.assertEqual(code,0);summary=json.loads(stream.getvalue())
        self.assertEqual(summary['schema'],f.CLI_SCHEMA);self.assertTrue(summary['program_fingerprints_verified'])
        self.assertFalse(summary['complete_backup'])
        for key in ('serial_sha256','job_id','files','archive_sha256'):self.assertNotIn(key,summary)
        with self.bound(world),patch.object(f,'_run',side_effect=AssertionError('replay')):
            with self.assertRaises(f.p.c.CaptureFailure):f.capture(**args)

    def test_bad_power_refuses_before_source_or_backend(self):
        args=self.args();args['battery_percent']=75
        with patch.object(f,'_prepare',side_effect=AssertionError('source')):
            with self.assertRaises(f.p.c.CaptureFailure):f.capture(**args)

    def test_existing_guard_stops_before_programs_without_removing_anything(self):
        world=self.world(guards={f.materials.GUARDS[0]:b'present'})
        value,args=self.call(world)
        self.assertEqual(value['phase'],'NEEDS_REVIEW');self.assertEqual(len(value['files']),1)
        self.assertTrue(value['facts']['service_stop_confirmed'])
        self.assertNotIn('wire:select:appFw.so',world.system.peer.trace)

    def test_stop_transport_failure_and_missing_return_never_complete(self):
        for name,options in (
            ('stop',{'service_options':{'faults':{('control',2):TimeoutError('stop')}}}),
            ('return',{'system_options':{'arrivals':{2:((),)}}})):
            world=self.world(**options);value,args=self.call(world,name)
            self.assertEqual(value['phase'],'NEEDS_REVIEW');self.assertTrue(value['facts']['materials_validated'])
            self.assertFalse(value['facts']['normal_usb_reappeared'])
            self.assertEqual(world.system.service_device.counts['control'],2)
            self.assertTrue(all(value['cleanup'].values()))

    def test_late_store_close_failure_preserves_complete_materials_but_fails_result(self):
        world=self.world();close=f.Store.close
        def failed(store):close(store);raise OSError('close')
        with patch.object(f.Store,'close',failed):value,args=self.call(world)
        self.assertEqual(value['phase'],'NEEDS_REVIEW')
        self.assertTrue(value['facts']['materials_validated'])
        self.assertTrue(any(error['stage']=='STORE_CLOSE' for error in value['errors']))

    def test_response_profile_is_off_by_default_and_rejects_other_versions(self):
        import struct
        from lutphoto.capturestore import Sink
        for enabled,version,accepted in ((False,3,False),(True,3,True),(True,4,False),(True,0,True)):
            channel=f._Channel('own');channel.profile_enabled=enabled
            spec=channel.requests['ram'];sink=Sink(spec.limit,exact=spec.exact,budget=channel.budget)
            channel.begin('ram',sink);channel.next_read()
            header=struct.pack('<IHH4B',1,64,1,version,0,0,0)
            try:
                if accepted:channel.feed(header)
                else:
                    with self.assertRaises(ValueError):channel.feed(header)
                    self.assertTrue(channel.unknown)
            finally:sink.close()


if __name__=='__main__':unittest.main()
