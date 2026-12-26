"""Read failure metadata from existing operations; no extra I/O or payload log."""
import json
import struct
import unittest
from unittest.mock import patch

from lutphoto import captureprobe as p
from research.tests import test_captureprobe as fixtures


class ReadBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ProbeTests(methodName='runTest');self.f.setUp();self.addCleanup(self.f.doCleanups)

    def run_probe(self,faults,name='probe'):
        world=self.f.world(service_options={'faults':faults});world.system.service_device.descriptor=p.J1_SERVICE_PROFILE
        result=self.f.call(world,self.f.args(name));return result,world

    def diagnostic(self,result):
        self.assertEqual(result['phase'],'NEEDS_REVIEW')
        self.assertEqual(result['errors'][0]['stage'],'READ_RAM_SNAPSHOT')
        self.assertFalse(result['facts']['service_stop_attempted']);self.assertTrue(result['facts']['protocol_outcome_unknown'])
        return result['errors'][0]['material']

    def test_header_profile_failure_saves_only_bounded_fields_without_relaxing(self):
        for i in range(1,6):
            fields=[1024,0x40,1,0,0,0,0];fields[i]+=1
            result,world=self.run_probe({('read',8):struct.pack('<IHH4B',*fields)},str(i));d=self.diagnostic(result)
            self.assertEqual(d['exchange_step'],'FEED');self.assertEqual(d['validation'],'HEADER_PROFILE')
            self.assertEqual(d['header'],dict(zip(('size','pfunc','sequence','version','micon','offset','response'),fields)))
            self.assertEqual(d['expected_pfunc'],0x40);self.assertEqual(d['expected_sequence'],1)
            self.assertEqual(d['payload_bytes'],0);self.assertEqual(d['transport'],{'boundary':'COMPLETE','returned_bytes':12})
            self.assertEqual(world.system.service_device.counts['read'],8)

    def test_short_header_exposes_length_not_bytes(self):
        result,world=self.run_probe({('read',8):b'PRIVATE'});d=self.diagnostic(result)
        self.assertEqual(d['validation'],'HEADER_LENGTH');self.assertIsNone(d['header'])
        self.assertEqual(d['transport']['returned_bytes'],7);self.assertEqual(d['read_results'],1)
        self.assertNotIn('PRIVATE',json.dumps(result));self.assertEqual(world.system.service_device.counts['read'],8)

    def test_declared_size_bound_remains_fatal_before_payload(self):
        result,world=self.run_probe({('read',8):struct.pack('<IHH4B',p.bk4.MAX_SNAPSHOT+1,0x40,1,0,0,0,0)})
        d=self.diagnostic(result);self.assertEqual(d['validation'],'HEADER_BOUNDS')
        self.assertEqual(d['payload_bytes'],0);self.assertEqual(d['frames'],1)
        self.assertEqual(world.system.service_device.counts['read'],8)

    def test_write_and_read_failures_report_existing_transport_boundary(self):
        for kind in ('write','read'):
            result,world=self.run_probe({(kind,8):fixtures.sdk.USBError(5,-1)},kind);d=self.diagnostic(result)
            self.assertEqual(d['exchange_step'],kind.upper());self.assertIsNone(d['header'])
            self.assertEqual(d['transport'],{'boundary':'SDK_CALL','returned_bytes':None})
            self.assertEqual(world.system.service_device.counts[kind],8)

    def test_payload_failure_keeps_header_but_never_payload_bytes(self):
        result,world=self.run_probe({('read',9):TimeoutError('PRIVATE_PAYLOAD')});d=self.diagnostic(result)
        self.assertEqual(d['exchange_step'],'READ');self.assertEqual(d['phase'],'data')
        self.assertIsNotNone(d['header']);self.assertEqual(d['payload_bytes'],0)
        self.assertIsNone(d['transport']['returned_bytes']);self.assertNotIn('PRIVATE_PAYLOAD',json.dumps(result))
        self.assertEqual(world.system.service_device.counts['read'],9)

    def test_material_precheck_does_not_reuse_auth_transport(self):
        original=p._ProbePort.exchange
        def fail_before(port,name,sink):
            port.owner.profile=(*port.owner.profile[:7],((0x81,2),(2,2)))
            return original(port,name,sink)
        with patch.object(p._ProbePort,'exchange',fail_before):result,world=self.run_probe({})
        # No material request was sent. Existing exit logic may try its local
        # guard; the changed descriptor still prevents any STOP control call.
        self.assertEqual(result['errors'][0]['stage'],'READ_RAM_SNAPSHOT')
        d=result['errors'][0]['material']
        self.assertEqual(d['exchange_step'],'PRECHECK');self.assertIsNone(d['transport'])
        self.assertIsNone(d['header']);self.assertEqual(d['requests'],0)
        self.assertEqual(world.system.service_device.counts['read'],7)
        self.assertEqual(world.system.service_device.counts['control'],1)

    def test_success_preserves_one_material_and_has_no_failure_metadata(self):
        result,world=self.run_probe({})
        self.assertEqual(result['phase'],'PROBE_COMPLETE');self.assertFalse(result['errors'])
        self.assertEqual(world.system.peer.trace,['wire:ram']);self.assertEqual(world.system.service_device.counts['control'],2)

    def test_auth_errors_never_have_stale_material_diagnostic(self):
        result,world=self.run_probe({('read',1):TimeoutError('auth')})
        self.assertIsNone(result['errors'][0]['material']);self.assertIsNotNone(result['errors'][0]['authentication'])


if __name__=='__main__':unittest.main()
