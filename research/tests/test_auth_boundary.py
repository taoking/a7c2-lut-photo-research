"""Authentication failure positions on self-made SDK/OS; never access USB."""
import json
from array import array
import unittest
from unittest.mock import patch

from lutphoto import captureprobe as p
from research.tests import test_captureprobe as fixtures, native_sdk_fixture as sdk
from research.tests.test_captureauth import response


REQUESTS=('CHALLENGE','PROOF','CHALLENGE','PROOF','CHALLENGE','PROOF','FINAL')


class AuthBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ProbeTests(methodName='runTest');self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def test_all_fourteen_io_positions_on_both_sides_keep_first_error_and_stop(self):
        for side in ('normal','service'):
            for exchange,request in enumerate(REQUESTS,1):
                for direction in ('write','read'):
                    with self.subTest(side=side,exchange=exchange,direction=direction):
                        world=self.f.world(**{side+'_options':{'faults':{(direction,exchange):sdk.USBError(5,-1)}}})
                        value=self.f.call(world,self.f.args(f'{side}-{exchange}-{direction}'))
                        error=value['errors'][0];position=error['authentication']
                        self.assertEqual(error['stage'],side.upper()+'_VERIFY')
                        self.assertEqual((error['errno'],error['backend_error_code']),(5,-1))
                        self.assertEqual(position,{'exchange':exchange,'request':request,'direction':direction,
                            'boundary':'DRIVER_CALL','requested_bytes':516,'returned_bytes':None,
                            'transport':{'boundary':'SDK_CALL','returned_bytes':None}})
                        device=getattr(world.system,side+'_device')
                        self.assertEqual(device.counts['write'],exchange)
                        self.assertEqual(device.counts.get('read',0),exchange-(direction=='write'))
                        self.assertFalse(value['facts'][side+'_authenticated'])
                        self.assertTrue(value['facts']['protocol_outcome_unknown'])
                        self.assertFalse(value['facts']['service_stop_attempted'])
                        self.assertEqual(device.counts['control'],1)
                        self.assertFalse(world.system.peer.trace)

    def test_descriptor_pre_and_post_failures_are_distinct_from_bulk_failure(self):
        ready=p.o._OwnedPort._ready
        for phase,exchange,direction in (('PRE',1,'write'),('POST',1,'write'),('PRE',7,'read'),('POST',7,'read')):
            world=self.f.world();caught=[]
            def checked(port,at=None):
                counts=world.system.normal_device.counts
                expected=(0,0) if (exchange,direction,phase)==(1,'write','PRE') else (
                    (1,0) if exchange==1 else (7,6) if phase=='PRE' else (7,7))
                if (not caught and port.pid==p.o.m.NORMAL and at==phase
                        and (counts.get('write',0),counts.get('read',0))==expected):
                    caught.append(True)
                    with patch.object(port.owner.host.ops,'descriptor',side_effect=sdk.USBError(5,-1)):
                        return ready(port,at)
                return ready(port,at)
            with patch.object(p.o._OwnedPort,'_ready',checked):
                value=self.f.call(world,self.f.args(phase+str(exchange)))
            self.assertEqual(caught,[True])
            position=value['errors'][0]['authentication']
            self.assertEqual((position['exchange'],position['direction']),(exchange,direction))
            self.assertEqual(position['boundary'],'DRIVER_CALL')
            self.assertEqual(position['transport'],{'boundary':phase+'_DESCRIPTOR',
                'returned_bytes':516 if phase=='POST' else None})
            self.assertFalse(value['facts']['normal_authenticated'])
            self.assertFalse(value['facts']['service_stop_attempted'])

    def test_protocol_rejections_follow_a_complete_read_and_do_not_expose_payload(self):
        for exchange,request in enumerate(REQUESTS,1):
            world=self.f.world(normal_options={'faults':{('read',exchange):response(0,b'PRIVATE_SENTINEL')}})
            value=self.f.call(world,self.f.args(str(exchange)))
            position=value['errors'][0]['authentication']
            self.assertEqual((position['exchange'],position['request']),(exchange,request))
            self.assertEqual((position['boundary'],position['direction'],position['returned_bytes']),('RESPONSE_CHECK','read',516))
            self.assertEqual(position['transport'],{'boundary':'COMPLETE','returned_bytes':516})
            self.assertNotIn('PRIVATE_SENTINEL',json.dumps(value))
            self.assertFalse(value['facts']['normal_authenticated'])

    def test_short_write_and_short_read_show_returned_length_without_next_transfer(self):
        for direction in ('write','read'):
            bad=515 if direction=='write' else bytes(515)
            world=self.f.world(normal_options={'faults':{(direction,1):bad}})
            value=self.f.call(world,self.f.args(direction));position=value['errors'][0]['authentication']
            self.assertEqual(position['direction'],direction)
            if direction=='write':
                self.assertEqual(position['transport'],{'boundary':'RESULT_CHECK','returned_bytes':515})
                self.assertEqual(world.system.normal_device.counts.get('read',0),0)
            else:
                self.assertEqual(position['boundary'],'TRANSFER_CHECK')
                self.assertEqual(position['returned_bytes'],515)
                self.assertEqual(world.system.normal_device.counts['write'],1)

    def test_auth_precheck_does_not_reuse_previous_write_observation(self):
        io=p.a._RawAuth._io
        def expired(auth,kind,raw=None,**kw):
            if kind=='read' and auth.driver.pid==p.o.m.NORMAL:auth.budget.deadline=auth.budget.clock()
            return io(auth,kind,raw,**kw)
        world=self.f.world()
        with patch.object(p.a._RawAuth,'_io',expired):value=self.f.call(world,self.f.args())
        position=value['errors'][0]['authentication']
        self.assertEqual(position['boundary'],'AUTH_PRECHECK');self.assertIsNone(position['transport'])
        self.assertEqual(world.system.normal_device.counts['write'],1)
        self.assertEqual(world.system.normal_device.counts.get('read',0),0)

    def test_nonbyte_sdk_results_are_not_reported_as_byte_lengths(self):
        for i,(direction,bad) in enumerate((('read',array('H',[1,2])),('write',b'PRIVATE_SENTINEL'),('write',True))):
            world=self.f.world(normal_options={'faults':{(direction,1):bad}})
            value=self.f.call(world,self.f.args(str(i)))
            position=value['errors'][0]['authentication']
            self.assertEqual(position['transport'],{'boundary':'RESULT_CHECK','returned_bytes':None})
            self.assertNotIn('PRIVATE_SENTINEL',json.dumps(value))

    def test_auth_view_guard_does_not_reuse_previous_write_observation(self):
        read=p._ProbeAuthView.read
        def rejected(view,maximum,timeout):
            view._port.authenticated=True
            return read(view,maximum,timeout)
        world=self.f.world()
        with patch.object(p._ProbeAuthView,'read',rejected):value=self.f.call(world,self.f.args())
        position=value['errors'][0]['authentication']
        self.assertEqual(position['boundary'],'DRIVER_CALL');self.assertIsNone(position['transport'])
        self.assertEqual(world.system.normal_device.counts.get('read',0),0)

    def test_success_preserves_wire_packets_counts_and_single_snapshot(self):
        world=self.f.world();value=self.f.call(world,self.f.args())
        self.assertEqual(value['phase'],'PROBE_COMPLETE');self.assertFalse(value['errors'])
        for device in (world.system.normal_device,world.system.service_device):
            self.assertEqual(device.written[:7],list(device.auth.expected))
        normal=world.system.normal_device
        self.assertEqual(normal.counts,{'control':1,'write':7,'read':7})
        self.assertEqual(world.system.service_device.counts['control'],2)
        self.assertEqual(world.system.peer.trace,['wire:ram'])

    def test_start_and_material_errors_have_no_stale_authentication_position(self):
        cases=({'normal_options':{'faults':{('control',1):sdk.USBError(5,-1)}}},
               {'service_options':{'faults':{('read',8):sdk.USBError(5,-1)}}})
        for i,options in enumerate(cases):
            world=self.f.world(**options);value=self.f.call(world,self.f.args(str(i)))
            self.assertIsNone(value['errors'][0]['authentication'])
            self.assertFalse(value['facts']['service_stop_attempted'])


if __name__=='__main__':unittest.main()
