"""J1 observation, below native methods with self-made SDK/OS only."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch

from lutphoto import captureprobe as p
from research.tests import test_captureprobe as fixtures


class InterfaceObservationTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ProbeTests(methodName='runTest');self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def call(self,world,name='interface'):
        args=self.f.args(name,service_interface_only=True)
        return self.f.call(world,args),args

    def assert_stopped(self,result,world,args):
        self.assertEqual(result['operation_mode'],'service-interface-only')
        self.assertEqual(result['phase'],'NEEDS_REVIEW')
        self.assertIsNone(result['snapshot'])
        for name in ('service_authenticated','snapshot_validated','service_stop_attempted',
                     'service_stop_confirmed','normal_usb_reappeared'):
            self.assertFalse(result['facts'][name])
        self.assertFalse(any(result['unproven'].values()))
        self.assertEqual(world.system.service_device.auth.used,0)
        self.assertEqual(world.system.peer.trace,[])
        service=[(name,d) for name,d in world.trace if d is not None and d.idProduct==p.o.m.SERVICE]
        self.assertFalse(any(name in ('claim','control','write','read','release','implicit-release') for name,d in service))
        self.assertFalse((args['directory']/p.SNAPSHOT).exists())

    def test_accepted_profile_stops_without_service_auth_or_snapshot(self):
        world=self.f.world();result,args=self.call(world)
        self.assert_stopped(result,world,args)
        observed=result['observations']['service_interface']
        self.assertEqual(observed['fields'],dict(vendor=1356,product=822,interface=0,alternate=0,
                                               **{'class':255},subclass=0,protocol=0))
        self.assertEqual(observed['endpoints'],[{'address':131,'attributes':2},{'address':4,'attributes':2}])
        self.assertTrue(observed['profile_accepted']);self.assertTrue(all(observed['checks'].values()))
        self.assertTrue(result['facts']['normal_authenticated']);self.assertFalse(result['errors'])
        self.assertTrue(all(result['cleanup'].values()))
        service=[d for name,d in world.trace if name=='configuration' and d.idProduct==p.o.m.SERVICE]
        self.assertEqual(len(service),1)

    def test_extra_endpoint_preserved_and_guard_stays_rejecting(self):
        world=self.f.world();device=world.system.service_device
        device.descriptor=(*device.descriptor[:7],((129,2),(2,2),(131,3)))
        result,args=self.call(world);self.assert_stopped(result,world,args)
        observed=result['observations']['service_interface']
        self.assertFalse(observed['profile_accepted'])
        self.assertEqual([k for k,v in observed['checks'].items() if not v],
                         ['exactly_two_endpoints','bulk_endpoints','one_in_one_out'])
        self.assertEqual(observed['endpoints'][-1],{'address':131,'attributes':3})
        with self.assertRaises(ValueError):p.o.m._profile(device.descriptor,p.o.m.SERVICE)
        other=self.f.world();other.system.service_device.descriptor=device.descriptor
        full=self.f.call(other,self.f.args('default-still-strict'))
        self.assertEqual(full['errors'][0]['stage'],'SERVICE_ARRIVAL')
        self.assertIsNone(full['observations']['service_interface'])

    def test_wrong_class_address_and_multiple_bulk_pairs_are_observed_not_used(self):
        base=(1356,822,0,0,255,0,0,((129,2),(2,2)))
        variants=[(*base[:4],8,*base[5:]),(*base[:7],((0,2),(129,2))),
                  (*base[:7],((129,2),(2,2),(131,2),(4,2))),(*base[:7],())]
        for i,value in enumerate(variants):
            world=self.f.world();world.system.service_device.descriptor=value
            result,args=self.call(world,str(i));self.assert_stopped(result,world,args)
            self.assertFalse(result['observations']['service_interface']['profile_accepted'])

    def test_descriptor_failure_has_no_invented_observation(self):
        world=self.f.world();original=fixtures.ProductDevice.get_active_configuration
        def fail(device):
            if device.idProduct==p.o.m.SERVICE:raise fixtures.sdk.USBError(5,-1)
            return original(device)
        with patch.object(fixtures.ProductDevice,'get_active_configuration',fail):result,args=self.call(world)
        self.assert_stopped(result,world,args)
        self.assertIsNone(result['observations']['service_interface'])
        self.assertEqual(result['errors'][0]['stage'],'SERVICE_INTERFACE')
        self.assertEqual(result['errors'][0]['backend_error_code'],-1)

    def test_normal_auth_failure_prevents_observation(self):
        world=self.f.world(normal_options={'faults':{('write',1):fixtures.sdk.USBError(5,-1)}})
        result,args=self.call(world);self.assert_stopped(result,world,args)
        self.assertIsNone(result['observations']['service_interface'])
        self.assertTrue(result['facts']['protocol_outcome_unknown'])
        self.assertEqual(result['errors'][0]['stage'],'NORMAL_VERIFY')

    def test_cleanup_failure_keeps_observation_and_is_not_completed(self):
        world=self.f.world(system_options={'faults':{('dispose',2):OSError('private-cleanup')}})
        result,args=self.call(world);self.assert_stopped(result,world,args)
        self.assertIsNotNone(result['observations']['service_interface'])
        self.assertFalse(result['cleanup']['owners']);self.assertTrue(result['errors'])
        self.assertNotIn('private-cleanup',json.dumps(result))

    def test_ack_failure_does_not_upgrade_local_observation(self):
        original=p._Run.event
        def failed(run,name,**details):
            if name=='ACK' and details.get('operation')=='SERVICE_INTERFACE':raise OSError('private-log')
            return original(run,name,**details)
        world=self.f.world()
        with patch.object(p._Run,'event',failed):result,args=self.call(world)
        self.assert_stopped(result,world,args)
        self.assertIsNone(result['observations']['service_interface'])
        self.assertEqual(result['errors'][0]['stage'],'SERVICE_INTERFACE')
        self.assertNotIn('private-log',json.dumps(result))

    def test_bad_mode_refused_before_device_and_cli_is_explicit(self):
        for i,value in enumerate((1,'true',None)):
            world=self.f.world()
            with self.f.bound(world),self.assertRaises(p.c.CaptureFailure):
                p.probe(**self.f.args(str(i),service_interface_only=value))
            self.assertFalse(world.trace)
        world=self.f.world();args=self.f.args('cli');argv=[]
        for name,value in args.items():argv.extend(('--'+name.replace('_','-'),str(value)))
        argv.append('--service-interface-only')
        with self.f.bound(world),contextlib.redirect_stdout(io.StringIO()) as stream:code=p.main(argv)
        self.assertEqual(code,1);self.assertEqual(json.loads(stream.getvalue())['phase'],'NEEDS_REVIEW')
        result=json.loads(args['receipt'].read_text());self.assert_stopped(result,world,args)

    def test_cancellation_after_descriptor_prevents_observation_ack(self):
        original=p._ProbeHost.step
        def step(host,name,action):
            if name=='DESCRIPTOR' and host.stage=='NORMAL_DEPARTED':
                def cancelled():
                    value=action();host.cancel.cancel();return value
                return original(host,name,cancelled)
            return original(host,name,action)
        world=self.f.world()
        with patch.object(p._ProbeHost,'step',step):result,args=self.call(world)
        self.assert_stopped(result,world,args)
        self.assertIsNone(result['observations']['service_interface'])
        self.assertEqual(result['errors'][0]['reason_type'],'OperationCancelled')

    def test_changed_port_and_multiple_devices_stop_before_descriptor(self):
        m=p.o.m
        for i,keys in enumerate(((m._Key(m.SERVICE,1,(7,),5),),
                                  (m._Key(m.SERVICE,1,(2,3),5),)*2)):
            world=self.f.world(system_options={'arrivals':{1:(keys,)}})
            result,args=self.call(world,str(i));self.assert_stopped(result,world,args)
            self.assertIsNone(result['observations']['service_interface'])
            self.assertEqual(result['errors'][0]['stage'],'SERVICE_INTERFACE')

    def test_numeric_whitelist_rejects_types_bounds_and_payloads(self):
        base=(1356,822,0,0,255,0,0,((129,2),(2,2)))
        bad=[list(base),(True,*base[1:]),(65536,*base[1:]),(*base[:4],256,*base[5:]),
             (*base[:7],[(129,2),(2,2)]),(*base[:7],((129,2),)*33),
             (*base[:7],((True,2),(2,2))),(*base[:7],((129,'PRIVATE_PAYLOAD'),(2,2)))]
        for value in bad:
            with self.assertRaises(ValueError) as caught:p._interface_observation(value)
            self.assertNotIn('PRIVATE_PAYLOAD',str(caught.exception))

    def test_independent_checks_identify_header_class_and_direction_mismatch(self):
        base=(1356,822,0,0,255,0,0,((129,2),(2,2)))
        for index,key,new in ((0,'sony_vendor',1),(1,'service_product',1),(2,'interface_zero',1),
                              (3,'alternate_zero',1),(4,'vendor_class',8)):
            value=list(base);value[index]=new;report=p._interface_observation(tuple(value))
            self.assertEqual([k for k,v in report['checks'].items() if not v],[key])
        report=p._interface_observation((*base[:7],((129,2),(130,2))))
        self.assertEqual([k for k,v in report['checks'].items() if not v],['one_in_one_out'])


if __name__=='__main__':unittest.main()
