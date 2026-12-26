"""Own reports/SDK and byte windows; no camera or target code execution."""
from dataclasses import replace
import json
import struct
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from lutphoto import reloadstate as q, workerinvoke as invoke, workerbuild, jobbudget
from lutphoto.capturestore import encoded
from research.tests import test_runtimeobserve as obs, test_workerinvoke as old, test_slotsettings as settings


def artifact(kind='boot',nonce=1):
    base=obs.artifact();contract=base.check()
    if kind=='boot':
        contract.update(schema='a7c2-boot-observer/1',report_bytes=368,nonce=f'{nonce:02x}'*32,
            memory_state='source',disk_state='target',memory_AP_sha256='11'*32,
            model_source_sha256='88'*32,ranges_header_sha256='99'*32,
            ranges=[{'offset':16,'virtual_offset':16,'bytes':1,'memory':'01','disk':'02'}])
    else:
        contract={'schema':'a7c2-fixed-wbi/1','report_bytes':192,'native_source_sha256':'aa'*32,
                  'header_sha256':'bb'*32,'AP_sha256':'11'*32,'CP_sha256':'22'*32,
                  'sysfs_sequence':['image_drop=1','image_mode=0']}
    raw=b'OWN-UNEXECUTABLE-'+kind.encode()+bytes([nonce]);build=json.loads(base.build)
    build.update(bytes=len(raw),sha256=q.w.sha(raw),contract_sha256=q.w.sha(encoded(contract)),
                 manifest_header_sha256=contract['header_sha256'])
    keys=('model_source_sha256','ranges_header_sha256') if kind=='boot' else ('native_source_sha256',)
    build.update({key:contract[key] for key in keys})
    return workerbuild._Built(kind,raw,encoded(contract),base.binding,encoded(build))


def boot_reports(art,mode=2,boot_id=b'11111111-2222-3333-4444-555555555555\n'):
    raw,probe=obs.reports(art)
    return raw+struct.pack('<II16s32s64s',1,1,f'{mode}\n'.encode(),b'*wbi4\n',boot_id),probe


def wbi_report(mode=1):
    return struct.pack('<8sII9q16s16s32s32sII',b'A7WBR001',1,mode,0,0,0,123,
        mode,0,mode,0,0,b'2\n',b'0\n' if mode else b'',b'*wbi4\n',b'*wbi4\n' if mode else b'',mode,0)


class Memory(old.MemoryFiles):
    def __init__(self,art,mode=2):super().__init__(art,0);self.image_mode=mode;self.keep_trigger=False
    def write(self,name,raw):
        self.trace.append(('write',name));self.files[name]=raw
        if name=='libJit.so':
            if self.art.kind=='boot':
                self.files['a7c2.runtime.result'],self.files['a7c2.probe.result']=boot_reports(self.art,self.image_mode)
            else:
                mode=struct.unpack('<8sII',self.files['a7c2.wbi.request'])[1]
                self.files['a7c2.wbi.result']=wbi_report(mode)
                if mode:self.image_mode=0
            if not self.keep_trigger:del self.files[name]


class ReloadTests(settings._Case):
    def test_boot_known_modes_and_range_boot_identity_fields(self):
        art=artifact()
        for mode in (0,2):
            report=q.parse_boot(*boot_reports(art,mode),art.check())
            self.assertEqual(report['image_mode'],mode);self.assertEqual(report['checked_AP_ranges'],1)
            self.assertFalse(report['cold_start_verified']);self.assertFalse(report['complete_AP_RAM_checked'])

    def test_boot_wrong_nonce_range_counts_mode_backend_uuid_padding_and_status_reject(self):
        art=artifact();raw,probe=boot_reports(art)
        for at,fmt,value in ((56,'32s',bytes(32)),(248,'I',2),(252,'I',0),(256,'16s',b'1\n'),
                            (272,'32s',b'wbi4\n'),(304,'64s',b'bad'),(16,'q',-5),(367,'B',1)):
            bad=bytearray(raw);struct.pack_into('<'+fmt,bad,at,value)
            with self.subTest(at=at),self.assertRaises(ValueError):q.parse_boot(bytes(bad),probe,art.check())

    def test_wbi_modes_and_every_mutation_evidence_are_strict(self):
        art=artifact('wbi')
        for mode in (0,1):self.assertEqual(q.parse_wbi(wbi_report(mode),mode,art.check())['mode'],mode)
        for at,fmt,value in ((16,'q',-5),(24,'q',1),(32,'q',1),(40,'q',0),(48,'q',0),(56,'q',-5),
                            (64,'q',0),(72,'q',-5),(80,'q',-5),(104,'16s',b'2\n'),(184,'I',0),(188,'I',1)):
            bad=bytearray(wbi_report());struct.pack_into('<'+fmt,bad,at,value)
            with self.subTest(at=at),self.assertRaises(ValueError):q.parse_wbi(bytes(bad),1,art.check())
        for mode in (-1,2,True):
            with self.assertRaises(ValueError):invoke._request(art,mode)
        bad=bytearray(wbi_report(0));struct.pack_into('<q',bad,48,1)
        with self.assertRaises(ValueError):q.parse_wbi(bytes(bad),0,art.check())

    def run_prepare(self,image_mode=2,fault=None):
        before,after,wbi=artifact(),artifact(nonce=2),artifact('wbi')
        store=self.store();memory=Memory(before,image_mode);trace=[]
        def call(art,mode,label):
            trace.append((art.kind,mode));memory.art=art
            if fault=='unknown' and art.kind=='wbi':raise TimeoutError('own pending device result')
            result=invoke._invoke(memory,art,mode,self.store())
            if fault=='no-persistence' and art.kind=='wbi':memory.image_mode=2
            if label=='after' and fault=='reboot':result['report']['boot_id_sha256']='ff'*32
            return result
        try:result=q._prepare(call,memory.stop,store,before,after,wbi)
        except BaseException:
            self.assertTrue(memory.stopped)
            if fault:self.assertTrue(memory.unknown)
            self.assertEqual(trace.count(('wbi',1)),1)
            raise
        return result,trace,memory

    def test_prepare_skips_wbi_if_mode_zero_and_checks_both_observations(self):
        result,trace,memory=self.run_prepare(0)
        self.assertEqual(trace,[('boot',0),('boot',0)]);self.assertFalse(result['wbi_attempted'])
        self.assertFalse(result['cold_start_verified']);self.assertFalse(memory.files)

    def test_prepare_mode_two_runs_wbi_once_and_requires_final_mode_zero(self):
        result,trace,memory=self.run_prepare()
        self.assertEqual(trace,[('boot',0),('wbi',1),('boot',0)])
        self.assertTrue(result['reload_component_checked']);self.assertFalse(result['camera_exit_verified'])
        self.assertFalse(memory.files)
        for fault in ('unknown','no-persistence','reboot'):
            with self.subTest(fault=fault),self.assertRaises((ValueError,TimeoutError)):self.run_prepare(fault=fault)

    def test_durable_wbi_intent_failure_issues_no_wbi(self):
        before,after,wbi=artifact(),artifact(nonce=2),artifact('wbi');store=self.store();memory=Memory(before);calls=[]
        def call(art,mode,label):calls.append(art.kind);return invoke._invoke(memory,art,mode,self.store())
        with patch.object(store,'event',side_effect=OSError('own fsync failure')),self.assertRaises(OSError):
            q._prepare(call,memory.stop,store,before,after,wbi)
        self.assertEqual(calls,['boot']);self.assertTrue(memory.stopped)

    def test_non_st_report_stops_and_unknown_wbi_report_is_not_cleaned(self):
        for kind in ('boot','wbi'):
            art=artifact(kind);memory=Memory(art);write=memory.write
            def corrupt(name,raw):
                write(name,raw)
                if name=='libJit.so':
                    result='a7c2.runtime.result' if kind=='boot' else 'a7c2.wbi.result'
                    memory.files[result]=b'bad'
            memory.write=corrupt
            with self.assertRaises(invoke.InvocationStopped):invoke._invoke(memory,art,0 if kind=='boot' else 1,self.store())
            self.assertTrue(memory.unknown);self.assertFalse(any(x[0]=='remove' for x in memory.trace))

    def test_postboot_comparison_requires_new_boot_and_same_loaded_disk_target(self):
        prepared,_,_=self.run_prepare();art=artifact();contract=art.check()
        after=q.parse_boot(*boot_reports(art,0,b'99999999-2222-3333-4444-555555555555\n'),contract)
        after['memory_state']='target'
        self.assertTrue(q.compare_after_boot(prepared,after,expected_state='target')['boot_id_changed_and_AP_ranges_match'])
        for field,value in (('boot_id_sha256',prepared['boot_id_sha256']),('memory_state','source'),('image_mode',2)):
            with self.assertRaises(ValueError):q.compare_after_boot(prepared,{**after,field:value},expected_state='target')

    def sdk_case(self,retained=False):
        # Reuse the existing self-made SDK setup but supply command responses
        # from this component's memory. No USB backend exists in this fixture.
        from array import array
        from lutphoto.captureprobe import _ProbePort,J1_SERVICE_PROFILE
        before,after,wbi=artifact(),artifact(nonce=2),artifact('wbi');arts=(before,after,wbi)
        memory=Memory(before);memory.keep_trigger=retained;pending=[];selected=[None];packets=[];device=object()
        prior=old.WorkerInvocationTests().prior();prior.budget.limit=64*1024*1024;prior.wire_limit=65*1024*1024
        def write(handle,ep,raw,timeout):
            self.assertIs(handle,device);self.assertEqual(ep,4);packets.append(raw)
            _,func,seq,*flags=struct.unpack_from('<IHH4B',raw);family,cmd=struct.unpack_from('<HH',raw,12)
            self.assertEqual((func,family),(0x40,0x1001));data=raw[16:];body=b'';status=0
            if cmd==15:selected[0]=data[1:-1].decode().rsplit('/',1)[-1]
            elif cmd==17:
                value=memory.read(selected[0]);status=0x10000006 if value is None else 0;body=value or b''
            elif cmd==16:
                if selected[0]=='libJit.so':memory.art=next(a for a in arts if a.blob==data[3:])
                memory.write(selected[0],data[3:])
            elif cmd==18:memory.remove(selected[0])
            else:self.fail('unexpected command')
            body=struct.pack('<I',status)+body;pending.extend((struct.pack('<IHH4B',len(body),0x40,seq,3,0,0,0),body));return len(raw)
        def read(handle,ep,maximum,timeout):
            self.assertIs(handle,device);self.assertEqual(ep,0x83);raw=pending.pop(0);self.assertLessEqual(len(raw),maximum);return array('B',raw)
        host=SimpleNamespace(budget=prior.budget,blocked=False,check=prior.budget.check,ops=SimpleNamespace(write=write,read=read,descriptor=lambda _:J1_SERVICE_PROFILE))
        owner=SimpleNamespace(key=SimpleNamespace(pid=0x0336),host=host,device=device,profile=J1_SERVICE_PROFILE,
            incoming=0x83,outgoing=4,closed=False,unknown=False,transition=False,claimed=True)
        port=_ProbePort(owner,prior,{});port.started=port.authenticated=True;deadline=prior.budget.deadline
        port.channel=invoke._Channel(prior,before,0,old.SOURCES)
        with patch.object(q.w,'load_sources',return_value=({},old.SOURCES)):
            result=q._prepare_on_port(port,'own',self.root/('sdk-'+str(retained)),before=before,after=after,wbi=wbi)
            count=212 if retained else 206
            self.assertTrue(result['reload_component_checked']);self.assertEqual(len(packets),count)
            self.assertEqual(port.channel.calls,count);self.assertEqual(port.channel.budget.deadline,deadline)
            with self.assertRaisesRegex(ValueError,'already claimed'):
                invoke._OwnedTransport(port,before,0,self.store(),'own')
        self.assertFalse(pending);self.assertFalse(memory.files)

    def test_exact_same_owned_port_sequences_include_retained_trigger_maximum(self):
        for retained in (False,True):self.sdk_case(retained)

    def test_budget_accounts_for_retained_trigger_and_keeps_original_caps(self):
        plan,_,_=settings.fixture()
        self.assertEqual(plan.request_bound,512)
        for direction in ('install','restore'):
            ledger=jobbudget._ledger(plan,direction)
            self.assertEqual(ledger['framed_request_bound'],sum(row['requests'] for row in ledger['operations']))
            self.assertGreater(ledger['framed_request_bound'],512);self.assertFalse(ledger['installable_budget'])
            self.assertIsNone(ledger['time_budget_seconds']);self.assertEqual(invoke.wire.MAX_REQUESTS,512)

    def test_verification_draft_budget_covers_files_settings_and_boot_cleanup(self):
        from lutphoto.jobrun import _Schedule
        plan,_,_=settings.fixture()
        schedule = _Schedule('verify_target', plan, plan.files, plan.files, {}, True)
        # Two 70-file rounds, two 22-property/two-snapshot rounds, and the
        # observed retained-trigger boot invocation (70 requests).
        self.assertEqual(schedule.ledger()['framed_request_bound'], 280 + 48 + 70)

    def test_boot_and_wbi_keep_reports_when_staging_cleanup_fails(self):
        for kind in ('boot', 'wbi'):
            art = artifact(kind); io = Memory(art); io.keep_trigger = True
            def fail(name):
                io.trace.append(('remove', name))
                raise TimeoutError('synthetic deletion failure')
            io.remove = fail
            with self.subTest(kind=kind), self.assertRaises(invoke.InvocationStopped):
                invoke._invoke(io, art, 0, self.store())
            self.assertIn(invoke.PATHS[kind][2], io.files)
            if kind == 'boot': self.assertIn('a7c2.probe.result', io.files)
            self.assertEqual(io.trace.count(('write', 'libJit.so')), 1)

    def test_elf_mapping_rejects_missing_or_ambiguous_segments(self):
        ap=bytearray(4096);ap[:6]=b'\x7fELF\x02\x01';struct.pack_into('<H',ap,18,183)
        struct.pack_into('<Q',ap,32,64);struct.pack_into('<HH',ap,54,56,1)
        struct.pack_into('<II6Q',ap,64,1,5,0,0x10000,0,4096,4096,4096)
        self.assertEqual(q._virtual(bytes(ap),512,16),0x10200)
        with self.assertRaises(ValueError):q._virtual(bytes(ap),4095,2)
        ap[120:176]=ap[64:120];struct.pack_into('<H',ap,56,2)
        with self.assertRaises(ValueError):q._virtual(bytes(ap),512,16)

if __name__=='__main__':unittest.main()
