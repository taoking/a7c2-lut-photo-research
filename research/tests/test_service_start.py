"""Service START PIPE is provisional only on J1 layout and actual SDK control."""
import json
import unittest
from unittest.mock import patch

from lutphoto import captureprobe as p
from research.tests import test_captureprobe as fixtures


class ServiceStartTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ProbeTests(methodName='runTest');self.f.setUp();self.addCleanup(self.f.doCleanups)

    def world(self,**kw):
        world=self.f.world(**kw);world.system.service_device.descriptor=p.J1_SERVICE_PROFILE;return world

    def run_probe(self,world,name='probe'):
        args=self.f.args(name);return self.f.call(world,args),args

    def test_both_pipes_require_full_auth_and_never_synthesize_start_ack(self):
        world=self.world(normal_options={'faults':{('control',1):fixtures.sdk.USBError(32,-9)}},
                         service_options={'faults':{('control',1):fixtures.sdk.USBError(32,-9)}})
        result,args=self.run_probe(world)
        self.assertEqual(result['phase'],'PROBE_COMPLETE');self.assertFalse(result['facts']['protocol_outcome_unknown'])
        self.assertEqual(result['service_start'],{'policy':'j1-layout-service-start-pipe-32-v1','control_status':'PIPE','boundary':'COMPLETE'})
        self.assertEqual(world.system.normal_device.counts['control'],1);self.assertEqual(world.system.service_device.counts['control'],2)
        self.assertEqual(world.system.peer.trace,['wire:ram'])
        events=[json.loads(v.read_bytes()) for v in (args['directory']/'events').glob('*.json')]
        for side in ('NORMAL','SERVICE'):
            self.assertEqual(sum(v['event']==side+'_START_PIPE' for v in events),1)
            self.assertFalse(any(v['event']=='ACK' and v['details'].get('operation')==side+'_START' for v in events))
            self.assertTrue(any(v['event']=='ACK' and v['details'].get('operation')==side+'_VERIFY' for v in events))

    def test_all_invalid_service_responses_leave_pipe_unknown_without_stop(self):
        def response(cmd):return p.a.AUTH.pack(~cmd&65535,0,bytes(512))
        for count in range(1,8):
            world=self.world(service_options={'faults':{('control',1):fixtures.sdk.USBError(32,-9),('read',count):response(0)}})
            result,_=self.run_probe(world,str(count))
            self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertTrue(result['facts']['protocol_outcome_unknown'])
            self.assertFalse(result['facts']['service_authenticated']);self.assertFalse(result['facts']['service_stop_attempted'])
            self.assertEqual(world.system.service_device.counts['control'],1);self.assertEqual(world.system.peer.trace,[])

    def test_nonexact_errors_remain_fatal_on_control(self):
        class Derived(fixtures.sdk.USBError):pass
        errors=[fixtures.sdk.USBError(5,-1),fixtures.sdk.USBError(60,-7),fixtures.sdk.USBError(32,None),
                fixtures.sdk.USBError(32.0,-9),fixtures.sdk.USBError(32,-9.0),Derived(32,-9),OSError(32,'pipe'),TimeoutError('late')]
        for i,error in enumerate(errors):
            world=self.world(service_options={'faults':{('control',1):error}});result,_=self.run_probe(world,str(i))
            self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertFalse(result['facts']['service_authenticated'])
            self.assertEqual(result['service_start']['control_status'],'UNKNOWN')
            self.assertEqual(result['errors'][0]['start_boundary'],'CONTROL');self.assertEqual(world.system.service_device.counts['control'],1)
            self.assertEqual(world.system.service_device.counts.get('write',0),0)

    def test_service_descriptor_pipe_is_never_provisional(self):
        original=p.o.m._NativeOps.descriptor
        for at in (2,3):
            world=self.world(service_options={'faults':{('control',1):fixtures.sdk.USBError(32,-9)}});calls=[]
            def descriptor(ops,device):
                if device.idProduct==p.o.m.SERVICE:
                    calls.append(1)
                    if len(calls)==at:raise fixtures.sdk.USBError(32,-9)
                return original(ops,device)
            with patch.object(p.o.m._NativeOps,'descriptor',descriptor):result,_=self.run_probe(world,str(at))
            self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertTrue(result['facts']['protocol_outcome_unknown'])
            self.assertEqual(result['errors'][0]['start_boundary'],'PRECHECK' if at==2 else 'POSTCHECK')
            self.assertEqual(world.system.service_device.counts.get('control',0),at-2)
            self.assertFalse(result['facts']['service_stop_attempted'])

    def test_pipe_logging_failure_never_authenticates_service(self):
        world=self.world(service_options={'faults':{('control',1):fixtures.sdk.USBError(32,-9)}});event=p.Store.event
        def failed(store,name,**details):
            if name=='SERVICE_START_PIPE':raise OSError('private event')
            return event(store,name,**details)
        with patch.object(p.Store,'event',failed):result,_=self.run_probe(world)
        self.assertTrue(result['facts']['protocol_outcome_unknown']);self.assertFalse(result['facts']['service_authenticated'])
        self.assertFalse(result['facts']['service_stop_attempted']);self.assertEqual(world.system.service_device.counts.get('write',0),0)

    def test_pipe_on_subsequent_auth_io_never_retries(self):
        for kind in ('write','read'):
            world=self.world(service_options={'faults':{('control',1):fixtures.sdk.USBError(32,-9),(kind,1):fixtures.sdk.USBError(32,-9)}})
            result,_=self.run_probe(world,kind)
            self.assertTrue(result['facts']['protocol_outcome_unknown']);self.assertFalse(result['facts']['service_stop_attempted'])
            self.assertEqual(world.system.service_device.counts[kind],1);self.assertEqual(world.system.service_device.counts['control'],1)

    def test_second_service_start_and_cancel_or_deadline_do_not_repeat_control(self):
        original=p._ProbePort.service_start
        for action in ('twice','cancel','deadline'):
            world=self.world(service_options={'faults':{('control',1):fixtures.sdk.USBError(32,-9)}})
            def altered(port):
                original(port)
                if action=='twice':original(port)
                elif action=='cancel':port.owner.host.cancel.request()
                else:port.budget.deadline=port.budget.clock()
            with patch.object(p._ProbePort,'service_start',altered):result,_=self.run_probe(world,action)
            self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertTrue(result['facts']['protocol_outcome_unknown'])
            self.assertFalse(result['facts']['service_authenticated']);self.assertEqual(world.system.service_device.counts['control'],1)

    def test_stop_pipe_requires_same_port_return_after_good_snapshot(self):
        world=self.world(service_options={'faults':{('control',1):fixtures.sdk.USBError(32,-9),('control',2):fixtures.sdk.USBError(32,-9)}})
        result,_=self.run_probe(world)
        self.assertTrue(result['facts']['snapshot_validated']);self.assertTrue(result['facts']['service_stop_attempted'])
        self.assertTrue(result['facts']['service_stop_confirmed']);self.assertFalse(result['facts']['protocol_outcome_unknown'])
        self.assertEqual(result['service_stop']['confirmation'],'NORMAL_RETURN')
        self.assertEqual(world.system.service_device.counts['control'],2)

    def test_legacy_two_endpoint_service_still_rejects_pipe(self):
        world=self.f.world(service_options={'faults':{('control',1):fixtures.sdk.USBError(32,-9)}})
        result,_=self.run_probe(world)
        self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertEqual(result['service_start']['control_status'],'UNKNOWN')
        self.assertFalse(result['facts']['service_authenticated']);self.assertFalse(result['facts']['service_stop_attempted'])


if __name__=='__main__':unittest.main()
