"""Independent on-disk reinspection and tamper cases on fake capture only."""
import hashlib
import json
import unittest

from lutphoto import capturefullinspect as i
from research.tests import test_capturefull as fixtures


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.FullTests(methodName='runTest');self.f.setUp();self.addCleanup(self.f.doCleanups)

    def make(self,name='full',**kw):
        value,args=self.f.call(self.f.world(**kw),name)
        self.assertEqual(value['phase'],'CAPTURE_COMPLETE',value['errors'])
        return value,args

    def inspect(self,args):
        with self.f.p.f.bound(self.f.world()):
            return i.inspect(args['archive'],args['directory'],args['receipt'])

    def rewrite(self,args,value):
        args['receipt'].write_bytes(i.f.encoded(value))

    def change_event(self,args,value,fn):
        records=[]
        for p in sorted((args['directory']/'events').iterdir()):records.append(json.loads(p.read_bytes()))
        fn(records)
        head='0'*64
        for n,record in enumerate(records):
            record.update(seq=n,previous_sha256=head);raw=i.f.encoded(record)
            (args['directory']/'events'/f'{n:08d}.json').write_bytes(raw);head=hashlib.sha256(raw).hexdigest()
        value['journal']={'records':len(records),'head_sha256':head};self.rewrite(args,value)

    def test_independent_complete_files_programs_snapshots_and_graph(self):
        value,args=self.make();checked=self.inspect(args)
        self.assertEqual(checked['classification'],'CONSISTENT_SERVICE_CAPTURE_RECORDS')
        self.assertEqual(checked['material_fingerprints_checked'],74)
        self.assertEqual(checked['snapshot_identities_reparsed'],4)
        self.assertTrue(checked['operation_graph_checked']);self.assertFalse(checked['hardware_attestation'])

    def test_rehashed_event_chain_cannot_hide_reread_omission(self):
        value,args=self.make()
        def change(records):
            target=next(r for r in reversed(records) if r['event']=='READ_ACK' and r['details']['request']=='read:cpapp-b.bin')
            target['details']['request']='read:appFw.so'
        self.change_event(args,value,change)
        with self.assertRaises(ValueError):self.inspect(args)

    def test_changed_material_rejected_even_when_receipt_hash_is_rewritten(self):
        value,args=self.make();name=i.i.CORE[0];path=args['directory']/name
        raw=bytes(len(path.read_bytes()));path.write_bytes(raw)
        value['files'][name]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()};self.rewrite(args,value)
        with self.assertRaises(ValueError):self.inspect(args)

    def test_partial_known_failure_is_never_complete(self):
        value,args=self.f.call(self.f.world(files=self.f.files|{'appFw.so':bytes(len(self.f.files['appFw.so']))}))
        checked=self.inspect(args)
        self.assertEqual(checked['classification'],'NEEDS_REVIEW');self.assertFalse(checked['operation_graph_checked'])
        self.assertEqual(checked['material_fingerprints_checked'],2)

    def test_forged_stop_ack_for_pipe_is_rejected(self):
        value,args=self.make()
        value['service_stop'].update(control_status='PIPE',confirmation='NORMAL_RETURN');self.rewrite(args,value)
        with self.assertRaises(ValueError):self.inspect(args)

    def test_returned_location_mismatch_and_extra_identity_claim_rejected(self):
        for kind in ('port','claim'):
            value,args=self.make(kind)
            if kind=='port':value['observations']['returned_location']['ports']=[8]
            else:value['unproven']['normal_identity_rechecked']=True
            self.rewrite(args,value)
            with self.assertRaises(ValueError):self.inspect(args)

    def test_old_schema_and_extra_material_are_rejected(self):
        for schema in ('a7c2-service-probe-result/7','a7c2-service-capture-result/1'):
            value,args=self.make(schema.rsplit('/',1)[0]);value['schema']=schema;self.rewrite(args,value)
            with self.assertRaises(ValueError):self.inspect(args)
        value,args=self.make('extra');path=args['directory']/'source/extra.bin';path.write_bytes(b'x');path.chmod(0o600)
        with self.assertRaises(ValueError):self.inspect(args)

    def test_read_version_claim_and_missing_snapshot_marker_are_rejected(self):
        for kind in ('version','snapshot'):
            value,args=self.make(kind)
            def change(records):
                if kind=='version':
                    next(r for r in records if r['event']=='READ_ACK')['details']['versions']=[4]
                else:next(r for r in records if r['event']=='SNAPSHOT_CHECKED')['details']['identity_matched']=False
            self.change_event(args,value,change)
            with self.assertRaises(ValueError):self.inspect(args)

    def test_rehashed_host_actions_cannot_move_outside_owned_connection_stage(self):
        value,args=self.make()
        def change(records):
            pair=[r for r in records if r['event'] in ('HOST_INTENT','HOST_ACK')
                  and r['details']['operation']=='CLAIM_INTERFACE'][:2]
            for record in pair:records.remove(record)
            at=next(n for n,r in enumerate(records) if r['event']=='SNAPSHOT_CHECKED')+1
            records[at:at]=pair
        self.change_event(args,value,change)
        with self.assertRaises(ValueError):self.inspect(args)


if __name__=='__main__':unittest.main()
