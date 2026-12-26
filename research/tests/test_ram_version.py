"""Observed version-3 RAM header profile; all data and SDKs are self-made."""
import contextlib
import struct
import unittest
from unittest.mock import patch

from lutphoto import captureprobe as p, captureprotocol as protocol
from research.tests import test_captureprobe as fixtures, test_captureprotocol as frames


@contextlib.contextmanager
def version3_reads(version=3):
    original=fixtures.ProductDevice.read
    def read(device,endpoint,size,*,timeout):
        raw=original(device,endpoint,size,timeout=timeout)
        if device.idProduct==p.o.m.SERVICE and size==12 and len(raw)==12:
            raw=bytearray(raw);raw[8]=version;return bytes(raw)
        return raw
    with patch.object(fixtures.ProductDevice,'read',read):yield


class RamVersionProbeTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ProbeTests(methodName='runTest');self.f.setUp();self.addCleanup(self.f.doCleanups)

    def run_probe(self,name='probe',*,exact=True,**options):
        world=self.f.world(**options)
        if exact:world.system.service_device.descriptor=p.J1_SERVICE_PROFILE
        with version3_reads():result=self.f.call(world,self.f.args(name))
        return result,world

    def test_exact_layout_version3_reads_one_snapshot_and_exits(self):
        result,world=self.run_probe()
        self.assertEqual(result['phase'],'PROBE_COMPLETE');self.assertFalse(result['errors'])
        self.assertTrue(result['facts']['snapshot_validated']);self.assertTrue(result['facts']['normal_usb_reappeared'])
        self.assertEqual(world.system.peer.trace,['wire:ram']);self.assertEqual(world.system.service_device.counts['control'],2)
        self.assertEqual((self.f.args()['directory']/p.SNAPSHOT).read_bytes(),self.f.files['ram'])

    def test_legacy_layout_does_not_enable_version3(self):
        result,world=self.run_probe(exact=False)
        self.assertEqual(result['phase'],'NEEDS_REVIEW')
        d=result['errors'][0]['material'];self.assertEqual(d['validation'],'HEADER_PROFILE')
        self.assertEqual(d['header']['version'],3);self.assertFalse(result['facts']['service_stop_attempted'])
        self.assertEqual(world.system.service_device.counts['read'],8)

    def test_version3_payload_transport_failure_still_unknown_without_stop(self):
        result,world=self.run_probe(service_options={'faults':{('read',9):TimeoutError('payload')}})
        self.assertTrue(result['facts']['protocol_outcome_unknown']);self.assertFalse(result['facts']['service_stop_attempted'])
        self.assertEqual(result['errors'][0]['material']['header']['version'],3)
        self.assertEqual(result['errors'][0]['material']['exchange_step'],'READ')
        self.assertEqual(world.system.service_device.counts['read'],9)

    def test_invalid_snapshot_and_stop_failure_do_not_become_success(self):
        result,world=self.run_probe('invalid',files=self.f.files|{'ram':bytes(len(self.f.files['ram']))})
        self.assertFalse(result['facts']['snapshot_validated']);self.assertTrue(result['facts']['service_stop_confirmed'])
        self.assertEqual(result['phase'],'NEEDS_REVIEW')
        result,world=self.run_probe('stop',service_options={'faults':{('control',2):TimeoutError('stop')}})
        self.assertTrue(result['facts']['snapshot_validated']);self.assertFalse(result['facts']['service_stop_confirmed'])
        self.assertFalse(result['facts']['normal_usb_reappeared']);self.assertEqual(result['phase'],'NEEDS_REVIEW')


class RamVersionFramingTests(unittest.TestCase):
    def setUp(self):
        self.f=frames.ProtocolTests(methodName='runTest');self.f.setUp();self.addCleanup(self.f.doCleanups)

    def channel(self,*,enable=True,restricted=True):
        c=protocol.OfflineChannel('synthetic',budget=self.f.budget)
        if restricted:c.requests={'ram':c.requests['ram']};c.guard_names=()
        c._probe_ram_version3=enable;self.f.c=c;self.f.begin();return c

    def test_observed_size_three_frames_and_fragmentation_preserve_payload(self):
        c=self.channel();raw=b'S'*2390264
        records=frames.transcript(raw,fragments=8192)
        records=[(kind,part[:8]+b'\x03'+part[9:] if kind=='header' and part else part) for kind,part in records]
        result=frames.deliver(c,records)
        self.assertEqual(result['payload']['bytes'],len(raw));self.assertEqual(c.sink.size,len(raw))
        self.assertEqual(c.frames,3);self.assertFalse(c.unknown);self.assertEqual(c.calls,1)

    def test_default_full_scope_and_nonboolean_enable_stay_strict(self):
        for i,options in enumerate(({'enable':False},{'restricted':False},{'enable':1})):
            c=self.channel(**options)
            with self.assertRaises(ValueError):c.feed(struct.pack('<IHH4B',1,64,1,3,0,0,0))
            self.assertTrue(c.unknown)

    def test_unobserved_version_flags_function_sequence_and_size_still_reject(self):
        cases=[(3,n) for n in (1,2,4,255)]+[(4,1),(5,1),(1,65),(2,2),(0,p.bk4.MAX_SNAPSHOT+1)]
        for field,value in cases:
            c=self.channel();header=[1,64,1,3,0,0,0];header[field]=value
            with self.assertRaises(ValueError):c.feed(struct.pack('<IHH4B',*header))
            self.assertTrue(c.unknown);self.assertEqual(c.sink.size,0)

    def test_bad_continuation_and_second_request_do_not_inherit_acceptance(self):
        c=self.channel();records=frames.transcript(b'S'*(protocol.FRAME+1),empty_boundaries=False)
        records=[(kind,part[:8]+b'\x03'+part[9:] if kind=='header' else part) for kind,part in records]
        kind,part=records[-2];self.assertEqual(kind,'header');records[-2]=(kind,part[:8]+b'\x04'+part[9:])
        with self.assertRaises(ValueError):frames.deliver(c,records)
        self.assertTrue(c.unknown)
        c=self.channel();frames.deliver(c,[('header',struct.pack('<IHH4B',1,64,1,3,0,0,0)),('data',b'S')])
        self.f.begin()
        with self.assertRaises(ValueError):c.feed(struct.pack('<IHH4B',1,64,2,3,0,0,0))
        self.assertTrue(c.unknown)


if __name__=='__main__':unittest.main()
