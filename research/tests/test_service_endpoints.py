"""J1 four-bulk layout: auth/data pair routing through self-made SDK only."""
import itertools
import unittest
from unittest.mock import patch

from lutphoto import captureprobe as p
from research.tests import test_captureprobe as fixtures


class ServiceEndpointTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ProbeTests(methodName='runTest');self.f.setUp();self.addCleanup(self.f.doCleanups)

    def world(self,**kw):
        world=self.f.world(**kw);world.system.service_device.descriptor=p.J1_SERVICE_PROFILE
        return world

    def run_probe(self,world,name='probe',**kw):
        return self.f.call(world,self.f.args(name,**kw))

    def test_real_layout_routes_all_auth_and_snapshot_io_to_first_pair(self):
        world=self.world();used=[];read=fixtures.ProductDevice.read;write=fixtures.ProductDevice.write
        def read_checked(device,endpoint,size,*,timeout):
            if device.idProduct==0x0336:
                self.assertEqual(endpoint,0x81);used.append(('read',endpoint))
            return read(device,endpoint,size,timeout=timeout)
        def write_checked(device,endpoint,raw,*,timeout):
            if device.idProduct==0x0336:
                self.assertEqual(endpoint,0x02);used.append(('write',endpoint))
            return write(device,endpoint,raw,timeout=timeout)
        with patch.object(fixtures.ProductDevice,'read',read_checked),patch.object(fixtures.ProductDevice,'write',write_checked):
            result=self.run_probe(world)
        self.assertEqual(result['phase'],'PROBE_COMPLETE');self.assertTrue(used)
        self.assertGreater(sum(kind=='read' for kind,_ in used),7)
        self.assertEqual(world.system.peer.trace,['wire:ram'])
        self.assertEqual(world.system.service_device.auth.used,16)
        self.assertTrue(result['facts']['service_stop_confirmed']);self.assertTrue(result['facts']['normal_usb_reappeared'])
        self.assertTrue(all(result['cleanup'].values()));self.assertFalse(result['errors'])

    def test_shared_full_capture_guard_remains_strict(self):
        with self.assertRaises(ValueError):p.o.m._profile(p.J1_SERVICE_PROFILE,p.o.m.SERVICE)
        self.assertFalse(p._interface_observation(p.J1_SERVICE_PROFILE)['profile_accepted'])

    def test_observer_still_stops_before_service_claim_and_auth(self):
        world=self.world();result=self.run_probe(world,service_interface_only=True)
        self.assertEqual(result['phase'],'NEEDS_REVIEW')
        self.assertFalse(result['observations']['service_interface']['profile_accepted'])
        self.assertEqual(world.system.service_device.auth.used,0);self.assertEqual(world.system.peer.trace,[])

    def test_other_order_or_extra_pair_never_claims_service(self):
        endpoints=p.J1_SERVICE_PROFILE[-1]
        variants=[(*p.J1_SERVICE_PROFILE[:7],eps) for eps in itertools.permutations(endpoints) if eps!=endpoints]
        variants.append((*p.J1_SERVICE_PROFILE[:7],endpoints+((0x85,2),(6,2))))
        for i,profile in enumerate(variants):
            world=self.world();world.system.service_device.descriptor=profile
            result=self.run_probe(world,str(i))
            self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertEqual(world.system.service_device.auth.used,0)
            self.assertEqual(world.system.counts.get('claim',0),1)

    def test_all_header_fields_and_endpoint_fields_remain_exact(self):
        variants=[]
        for i,value in enumerate(p.J1_SERVICE_PROFILE[:7]):
            changed=list(p.J1_SERVICE_PROFILE);changed[i]=value+1
            with self.assertRaises(ValueError):
                p._ProbeHost.__new__(p._ProbeHost)._profile_endpoints(tuple(changed),p.o.m.SERVICE)
            # The fake SDK obtains vendor/product from its location key, not
            # from the configurable interface tuple. Other fields reach it.
            if i>=2:variants.append(tuple(changed))
        for i in (2,3,5,6):
            changed=list(p.J1_SERVICE_PROFILE);changed[i]=False
            # Exercise invalid internal values directly as well.
            with self.assertRaises(ValueError):
                p._ProbeHost.__new__(p._ProbeHost)._profile_endpoints(tuple(changed),p.o.m.SERVICE)
        for i,endpoint in enumerate(p.J1_SERVICE_PROFILE[-1]):
            for j in (0,1):
                eps=list(p.J1_SERVICE_PROFILE[-1]);v=list(endpoint);v[j]+=1;eps[i]=tuple(v)
                variants.append((*p.J1_SERVICE_PROFILE[:7],tuple(eps)))
        for i,profile in enumerate(variants):
            world=self.world();world.system.service_device.descriptor=profile
            result=self.run_probe(world,str(i))
            self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertEqual(world.system.service_device.auth.used,0)

    def test_terminal_pair_change_after_claim_stops_before_transfer(self):
        world=self.world();original=fixtures.ProductDevice.ctrl_transfer
        def change(device,*request,timeout):
            result=original(device,*request,timeout=timeout)
            if device.idProduct==0x0336:
                d=world.system.service_device
                d.descriptor=(*d.descriptor[:7],((0x81,2),(2,2),(0x85,2),(6,2)))
            return result
        with patch.object(fixtures.ProductDevice,'ctrl_transfer',change):result=self.run_probe(world)
        self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertTrue(result['facts']['protocol_outcome_unknown'])
        self.assertFalse(result['facts']['service_authenticated']);self.assertFalse(result['facts']['service_stop_attempted'])
        self.assertEqual(world.system.service_device.auth.used,1)

    def test_service_auth_failure_never_tries_second_pair_or_stop(self):
        world=self.world(service_options={'faults':{('read',1):TimeoutError('auth')}})
        result=self.run_probe(world)
        self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertTrue(result['facts']['protocol_outcome_unknown'])
        self.assertFalse(result['facts']['service_stop_attempted']);self.assertEqual(world.system.service_device.counts['control'],1)
        self.assertEqual(world.system.peer.trace,[])

    def test_stop_and_return_failure_do_not_become_snapshot_success(self):
        world=self.world(service_options={'faults':{('control',2):TimeoutError('stop')}})
        result=self.run_probe(world,'stop')
        self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertTrue(result['facts']['snapshot_validated'])
        self.assertFalse(result['facts']['service_stop_confirmed']);self.assertFalse(result['facts']['normal_usb_reappeared'])
        self.assertEqual(world.system.service_device.counts['control'],2)
        world=self.world();find=world.core.find
        def missing(**kw):return [] if world.system.phase==2 else list(find(**kw))
        with patch.object(world.core,'find',side_effect=missing):result=self.run_probe(world,'return')
        self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertTrue(result['facts']['service_stop_confirmed'])
        self.assertFalse(result['facts']['normal_usb_reappeared'])


if __name__=='__main__':unittest.main()
