"""A precise STOP PIPE is provisional until independent same-port return."""
import json
import unittest
from unittest.mock import patch
from lutphoto import captureprobe as p
from research.tests import test_captureprobe as fixtures


class ServiceStopTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ProbeTests(methodName='runTest');self.f.setUp();self.addCleanup(self.f.doCleanups)

    def world(self,*,exact=True,error=None,**kw):
        world=self.f.world(service_options={'faults':{('control',2):fixtures.sdk.USBError(32,-9) if error is None else error}},**kw)
        if exact:world.system.service_device.descriptor=p.J1_SERVICE_PROFILE
        return world

    def run_probe(self,world,name='probe'):
        args=self.f.args(name);return self.f.call(world,args),args

    def test_pipe_has_no_stop_ack_and_requires_return_to_confirm(self):
        world=self.world();result,args=self.run_probe(world)
        self.assertEqual(result['phase'],'PROBE_COMPLETE');self.assertFalse(result['facts']['protocol_outcome_unknown'])
        self.assertEqual(result['service_stop'],{'policy':'j1-snapshot-stop-pipe-return-v1','control_status':'PIPE','boundary':'COMPLETE','confirmation':'NORMAL_RETURN'})
        events=[json.loads(f.read_bytes()) for f in (args['directory']/'events').glob('*.json')]
        self.assertEqual(sum(e['event']=='SERVICE_STOP_PIPE' for e in events),1)
        self.assertFalse(any(e['event']=='ACK' and e['details'].get('operation')=='SERVICE_STOP' for e in events))
        self.assertEqual(world.system.service_device.counts['control'],2)
        self.assertTrue(result['facts']['normal_usb_reappeared'])

    def test_missing_return_leaves_pipe_unconfirmed_and_unknown(self):
        world=self.world();find=world.core.find
        def missing(**kw):
            values=list(find(**kw));return [] if world.system.phase==2 else values
        with patch.object(world.core,'find',side_effect=missing):result,_=self.run_probe(world)
        self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertTrue(result['facts']['protocol_outcome_unknown'])
        self.assertFalse(result['facts']['service_stop_confirmed']);self.assertIsNone(result['service_stop']['confirmation'])
        self.assertEqual(world.system.service_device.counts['control'],2)

    def test_wrong_port_or_multiple_return_never_confirms_pipe(self):
        for multi in (False,True):
            key=p.o.m._Key(p.o.m.NORMAL,1,(1,9),6);row=(key,key) if multi else (key,)
            world=self.world(system_options={'arrivals':{2:(row,)}});result,_=self.run_probe(world,str(multi))
            self.assertFalse(result['facts']['service_stop_confirmed']);self.assertTrue(result['facts']['protocol_outcome_unknown'])

    def test_unvalidated_snapshot_legacy_layout_or_other_error_stay_fatal(self):
        class Derived(fixtures.sdk.USBError):pass
        cases=[{'exact':False},{'files':self.f.files|{'ram':bytes(len(self.f.files['ram']))}}]
        cases += [{'error':e} for e in (fixtures.sdk.USBError(5,-1),fixtures.sdk.USBError(32,None),
                   fixtures.sdk.USBError(32.0,-9),fixtures.sdk.USBError(32,-9.0),Derived(32,-9),OSError(32,'pipe'))]
        for index,kw in enumerate(cases):
            result,unused=self.run_probe(self.world(**kw),str(index))
            self.assertFalse(result['facts']['service_stop_confirmed']);self.assertTrue(result['facts']['protocol_outcome_unknown'])
            self.assertEqual(result['service_stop']['control_status'],'UNKNOWN')
            self.assertEqual(result['errors'][-1]['stop_boundary'],'CONTROL')

    def test_precheck_pipe_is_not_control_success(self):
        original=p._ProbePort.service_stop
        def stop(port,observation,**kw):
            with patch.object(port.owner.host.ops,'descriptor',side_effect=fixtures.sdk.USBError(32,-9)):
                return original(port,observation,**kw)
        world=self.world()
        with patch.object(p._ProbePort,'service_stop',stop):result,_=self.run_probe(world)
        self.assertEqual(result['errors'][-1]['stop_boundary'],'PRECHECK')
        self.assertEqual(result['service_stop']['control_status'],'NOT_ATTEMPTED')
        self.assertEqual(world.system.service_device.counts['control'],1)

    def test_stop_transition_never_queries_disappearing_service_descriptor(self):
        world=self.world();descriptor=p.o.m._NativeOps.descriptor
        def checked(ops,device):
            if device.idProduct==p.o.m.SERVICE and world.system.service_device.counts.get('control',0)>=2:
                raise AssertionError('No descriptor read after STOP')
            return descriptor(ops,device)
        with patch.object(p.o.m._NativeOps,'descriptor',checked):result,_=self.run_probe(world)
        self.assertEqual(result['phase'],'PROBE_COMPLETE')

    def test_pipe_journal_or_cancel_failure_prevents_return_confirmation(self):
        original=p.Store.event
        for cancel in (False,True):
            def event(store,name,**details):
                if name=='SERVICE_STOP_PIPE':
                    if cancel:
                        import signal
                        signal.getsignal(signal.SIGTERM)(signal.SIGTERM,None)
                    else:raise OSError('event')
                return original(store,name,**details)
            world=self.world()
            with patch.object(p.Store,'event',event):result,_=self.run_probe(world,str(cancel))
            self.assertTrue(result['facts']['protocol_outcome_unknown']);self.assertFalse(result['facts']['service_stop_confirmed'])
            self.assertFalse(result['facts']['normal_usb_reappeared']);self.assertEqual(world.system.service_device.counts['control'],2)

    def test_second_stop_refused_without_second_request(self):
        original=p._ProbePort.service_stop
        def twice(port,observation,**kw):
            original(port,observation,**kw);return original(port,observation,**kw)
        world=self.world()
        with patch.object(p._ProbePort,'service_stop',twice):result,_=self.run_probe(world)
        self.assertEqual(result['phase'],'NEEDS_REVIEW');self.assertTrue(result['facts']['protocol_outcome_unknown'])
        self.assertEqual(world.system.service_device.counts['control'],2)


if __name__=='__main__':unittest.main()
