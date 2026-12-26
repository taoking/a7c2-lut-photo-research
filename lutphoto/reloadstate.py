"""Bound AP/boot observation and fixed vendor WBI; no device CLI or power calls.

QAQLeonard v2.1 WBI/runtime and fixed v3.0.3 probe/model provenance. Components
must be surrounded by the future outer source/identity/settings/session gate.
"""
import json
from pathlib import Path
import re
import secrets
import struct

from . import runtimeobserve as observe, runtimebinding as r, settingsplan as s, workerbuild, workercontracts as w
from .capturestore import Store, encoded

PIN = w.ROOT / 'research/upstream-reload.lock.json'
SOURCE = Path(__file__).parent / 'native/boot_observe.c'
BOOT_BYTES = 368
WBI = struct.Struct('<8sII9q16s16s32s32sII')
# Exact fixed v2.1 runtime.c reference ranges, supplemented by every derived
# AP transition byte; CP is completely read on disk, not inspected in RAM.
REFERENCE = ((0x3528804,112),(0x4b2ed19,2),(0x59892b8,40),
             (0x5989370,40),(0x4b4a5e4,12),(0x4b3b544,12))


def _virtual(ap, at, length):
    if ap[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H',ap,18)[0] != 183:
        raise ValueError('Complete little-endian AArch64 ELF required')
    start = struct.unpack_from('<Q',ap,32)[0]; size, count = struct.unpack_from('<HH',ap,54)
    if size != 56 or not 1 <= count <= 32 or start + count*size > len(ap):
        raise ValueError('Bounded program headers required')
    matches = []
    for index in range(count):
        kind, flags, offset, va, _, stored, memory, _ = struct.unpack_from('<II6Q',ap,start+index*size)
        if kind == 1 and offset <= at and at+length <= offset+stored:
            if not flags & 4 or stored > memory or offset+stored > len(ap):
                raise ValueError('Invalid AP file-backed readable load')
            matches.append(va+at-offset)
    if len(matches) != 1 or not 0 <= matches[0] < 2**48 or matches[0]+length >= 2**48:
        raise ValueError('Unique bounded AP virtual mapping required')
    return matches[0]


def _ranges(inputs, review, memory_state, disk_state):
    spans = [(at,at+length) for at,length in REFERENCE]
    spans += [(row.at,row.at+len(row.before)) for row in review.transitions['AP'].changes]
    merged = []
    for begin,end in sorted(spans):
        if not 0 <= begin < end <= len(inputs.ap): raise ValueError('AP range extent differs')
        if merged and begin <= merged[-1][1]: merged[-1][1] = max(end,merged[-1][1])
        else: merged.append([begin,end])
    memory = inputs.ap if memory_state == 'source' else review.programs['AP']
    disk = inputs.ap if disk_state == 'source' else review.programs['AP']
    rows = []
    for begin,end in merged:
        for at in range(begin,end,4096):
            length = min(4096,end-at); va = _virtual(inputs.ap,at,length)
            if _virtual(review.programs['AP'],at,length) != va: raise ValueError('Target AP mapping changed')
            rows.append({'offset':at,'virtual_offset':va,'bytes':length,
                         'memory':memory[at:at+length].hex(),'disk':disk[at:at+length].hex()})
    if not 1 <= len(rows) <= 512 or sum(row['bytes'] for row in rows)>16384:
        raise ValueError('AP observation manifest exceeds native budget')
    header = ['struct APRange {u64 file_offset,virtual_offset;u32 length;const u8 *memory,*disk;};']
    for i,row in enumerate(rows):
        header.append(f'static const u8 mem_{i}[]={w.cbytes(bytes.fromhex(row["memory"]))},disk_{i}[]={w.cbytes(bytes.fromhex(row["disk"]))};')
    header += ['static const struct APRange ap_ranges[]={' + ','.join(
        f'{{{row["offset"]}UL,{row["virtual_offset"]}UL,{row["bytes"]},mem_{i},disk_{i}}}' for i,row in enumerate(rows)) + '};',
        f'static const u32 range_count={len(rows)};']
    return rows, ('\n'.join(header)+'\n').encode()


def _contract(contract, kind):
    if kind == 'boot':
        observe._contract({**contract,'schema':'a7c2-runtime-observer/1','report_bytes':248})
        if (contract['schema'] != 'a7c2-boot-observer/1' or contract['report_bytes'] != BOOT_BYTES
                or contract['memory_state'] not in ('source','target') or contract['disk_state'] not in ('source','target')
                or not 1 <= len(contract['ranges']) <= 512):
            raise ValueError('Bound boot/AP observation contract required')
        for key in ('model_source_sha256','ranges_header_sha256','memory_AP_sha256'):
            w.hash_bytes(contract[key])
    elif kind == 'wbi':
        if (contract['schema'] != 'a7c2-fixed-wbi/1' or contract['report_bytes'] != WBI.size
                or contract['sysfs_sequence'] != ['image_drop=1','image_mode=0']):
            raise ValueError('Fixed vendor WBI contract required')
        for key in ('native_source_sha256','header_sha256','AP_sha256','CP_sha256'):
            w.hash_bytes(contract[key])
    else: raise ValueError('Unknown reload component')
    return contract


def build(archive, bundle, directory, sources, *, memory_state='source', disk_state='source'):
    if memory_state not in ('source','target') or disk_state not in ('source','target'):
        raise ValueError('Explicit source/derived-target program states required')
    source, output = Path(bundle).absolute(), Path(directory).absolute()
    if source != source.resolve(strict=True) or output == source or source in output.parents or output in source.parents:
        raise ValueError('Canonical input and separate exclusive output required')
    r.verify_sources(sources); pin, fixed = w.load_sources(archive,inventory=PIN)
    store=Store(directory); artifacts={}
    try:
        store.require_space(8*1024*1024)
        with s.b._open_bundle(archive,bundle) as (policy,inputs,review,binding):
            slot=review.report['selected_slot']; header, base=r._metadata(policy,inputs.ap,slot,sources)
            stock=next(row for row in policy.sources if row.kind=='stock')
            if len(inputs.cp)!=stock.cp_bytes or w.sha(inputs.cp)!=stock.cp_sha: raise ValueError('Complete original CP required')
            for offset,code in w.literal(sources[r.PYTHON_SOURCE],'SIGNATURES').items():
                if review.programs['AP'][offset:offset+len(bytes.fromhex(code))]!=bytes.fromhex(code):
                    raise ValueError('Derived target changes fixed guard')
            descriptor=s.b.p._descriptor_bindings
            if descriptor(inputs.ap,[slot],policy)!=descriptor(review.programs['AP'],[slot],policy):
                raise ValueError('Derived target changes descriptors')
            rows, ranges=_ranges(inputs,review,memory_state,disk_state)
            nonce=secrets.token_bytes(32)
            if nonce==bytes(32): raise ValueError('Nonzero fresh build nonce required')
            header+=(f'static const u32 observation_slot={slot};\nstatic const u8 observation_nonce[]={w.cbytes(nonce)};\n').encode()
            native,model=SOURCE.read_bytes(),observe.SOURCE.read_bytes()
            disk_ap=inputs.ap if disk_state=='source' else review.programs['AP']
            disk_cp=inputs.cp if disk_state=='source' else review.programs['CP']
            memory_ap=inputs.ap if memory_state=='source' else review.programs['AP']
            contract={**base,'schema':'a7c2-boot-observer/1','nonce':nonce.hex(),'report_bytes':BOOT_BYTES,
                      'memory_state':memory_state,'disk_state':disk_state,'memory_AP_sha256':w.sha(memory_ap),
                      'AP_sha256':w.sha(disk_ap),'CP_sha256':w.sha(disk_cp),'native_state_writes':False,
                      'observer_source_sha256':w.sha(native),'model_source_sha256':w.sha(model),
                      'probe_source_sha256':w.sha(sources['src/fl23/native/probe.c']),
                      'header_sha256':w.sha(header),'ranges_header_sha256':w.sha(ranges),'ranges':rows,
                      'complete_AP_RAM_checked':False,'CP_RAM_checked':False}
            _contract(contract,'boot');store.event('BOOT_COMPILE_INTENT',binding=binding)
            report,raw=observe._compile(header,sources,native,extra_sources={'model.c':model,'ranges.h':ranges},
                extra_assertions='_Static_assert(sizeof(struct BootObservation)==368,"boot ABI");\n'
                '_Static_assert(__builtin_offsetof(struct BootObservation,count)==248,"range count");\n'
                '_Static_assert(__builtin_offsetof(struct BootObservation,image_mode)==256,"mode");\n'
                '_Static_assert(__builtin_offsetof(struct BootObservation,image_dev)==272,"dev");\n'
                '_Static_assert(__builtin_offsetof(struct BootObservation,boot_id)==304,"boot id");\n')
            report.update(model_source_sha256=w.sha(model),ranges_header_sha256=w.sha(ranges))
            contracts={'boot':contract}; builds={'boot':(report,raw)}
            native=fixed['src/fl23/native/wbi.c']; empty=b'/* fixed unmodified v2.1 WBI; no generated settings */\n'
            wc={'schema':'a7c2-fixed-wbi/1','report_bytes':192,'native_source_sha256':w.sha(native),
                'header_sha256':w.sha(empty),'AP_sha256':w.sha(disk_ap),'CP_sha256':w.sha(disk_cp),
                'source_archive_sha256':pin['archive_sha256'],'sysfs_sequence':['image_drop=1','image_mode=0']}
            store.event('WBI_COMPILE_INTENT',binding=binding)
            report,raw=observe._compile(empty,sources,native,model_assertions=False,
                extra_assertions='_Static_assert(sizeof(struct Report)==192,"WBI ABI");\n'
                '_Static_assert(sizeof(struct Request)==16,"request ABI");\n'
                '_Static_assert(__builtin_offsetof(struct Report,before_mode)==88,"WBI strings");\n'
                '_Static_assert(__builtin_offsetof(struct Report,fresh_drop_log)==184,"WBI log");\n')
            report.pop('probe_source_sha256');report['native_source_sha256']=report.pop('observer_source_sha256')
            contracts['wbi']=wc;builds['wbi']=(report,raw)
            for kind,contract in contracts.items():
                report,raw=builds[kind]
                report.update(contract_sha256=w.sha(encoded(contract)),binding_sha256=w.sha(encoded(binding)))
                artifact=workerbuild._Built(kind,raw,encoded(contract),encoded(binding),encoded(report));artifact.check()
                store.put('source/'+kind+'.elf',raw,limit=65536)
                store.put('evidence/'+kind+'-contract.json',artifact.contract);artifacts[kind]=artifact
            result={'schema':'a7c2-reload-build/1',**binding,'contracts':contracts,
                    'builds':{k:v[0] for k,v in builds.items()},'device_operations':False,'restore_verified':False}
        for name,info in tuple(store.documents.items()):store.verify(name,info)
        store.put('build.private.json',encoded(result));store.event('RELOAD_BUILD_COMPLETE')
    finally:store.close()
    return result,artifacts


def _text(raw):
    value,separator,padding=raw.partition(b'\0')
    if not separator or any(padding): raise ValueError('Exact terminated boot field required')
    return value


def parse_boot(raw, probe, contract):
    _contract(contract,'boot')
    if type(raw) is not bytes or len(raw)!=BOOT_BYTES:raise ValueError('Exactly 368 boot report bytes required')
    result=observe.parse_reports(raw[:248],probe,{**contract,'schema':'a7c2-runtime-observer/1','report_bytes':248})
    count,checked=struct.unpack_from('<II',raw,248)
    mode,dev,boot_id=map(_text,(raw[256:272],raw[272:304],raw[304:368]))
    if count!=len(contract['ranges']) or checked!=count or mode not in (b'0\n',b'2\n') or dev!=b'*wbi4\n':
        raise ValueError('AP range verification or retained-image state differs')
    if re.fullmatch(rb'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\n',boot_id) is None:
        raise ValueError('Exact boot UUID required')
    result.update(schema='a7c2-boot-observation/1',report_sha256=w.sha(raw),
                  checked_AP_ranges=count,memory_state=contract['memory_state'],disk_state=contract['disk_state'],
                  boot_id_sha256=w.sha(boot_id),image_mode=int(mode[:1]),image_backend='wbi4',
                  complete_AP_RAM_checked=False,CP_RAM_checked=False,cold_start_verified=False)
    return result


def parse_wbi(raw,mode,contract):
    _contract(contract,'wbi')
    if type(mode) is not int or mode not in (0,1) or type(raw) is not bytes or len(raw)!=192:
        raise ValueError('Exact fixed WBI mode/report required')
    v=WBI.unpack(raw)
    if v[:3]!=(b'A7WBR001',1,mode) or any(v[i] for i in (3,4,5,17)) or v[6]<=0:
        raise ValueError('WBI status/cleanup/root/PID/reserved differ')
    if _text(v[12])!=b'2\n' or _text(v[14])!=b'*wbi4\n':raise ValueError('Unknown WBI initial state')
    if mode==1:
        if v[7:12]!=(1,0,1,0,0) or v[16]!=1 or _text(v[13])!=b'0\n' or _text(v[15])!=b'*wbi4\n':
            raise ValueError('WBI writes/readbacks/fresh drop log incomplete')
    elif any(v[7:12]) or any(v[13]) or any(v[15]) or v[16]:raise ValueError('Read-only WBI report contains effects')
    return {'schema':'a7c2-wbi-report/1','mode':mode,'pid':v[6],'fresh_drop_log':bool(v[16]),
            'report_sha256':w.sha(raw),'report_structure_checked':True,'cold_start_verified':False,'restore_verified':False}


def _pair(before,after,wbi):
    for artifact,kind in ((before,'boot'),(after,'boot'),(wbi,'wbi')):
        if type(artifact) is not workerbuild._Built or artifact.kind!=kind:raise ValueError('Builder-bound reload artifacts required')
        artifact.check()
    first,last,wc=before.check(),after.check(),wbi.check()
    if (before.binding!=after.binding or before.binding!=wbi.binding or first['nonce']==last['nonce']
            or before.blob==after.blob):raise ValueError('Distinct observations of the same bundle required')
    for key in ('memory_state','disk_state','memory_AP_sha256','AP_sha256','CP_sha256','slot','ranges'):
        if first[key]!=last[key]:raise ValueError('Reload observation states differ')
    if any(wc[key]!=first[key] for key in ('AP_sha256','CP_sha256')):raise ValueError('WBI program binding differs')


def _prepare(invoke,stop,store,before,after,wbi,*,expected_boot=None):
    """Boot/WBI subphase only; outer full-file/settings guards still required."""
    attempted=False
    try:
        _pair(before,after,wbi)
        first=invoke(before,0,'before')['report']
        if not first['runtime_already_ST']:raise ValueError('Already-ST scope required')
        if expected_boot is not None:
            for key in ('boot_id_sha256','pid','base','bases','current','memory_state'):
                if first[key]!=expected_boot[key]:raise ValueError('Boot/model changed since whole-job entry')
        if first['image_mode']==2:
            store.event('WBI_INTENT',boot_id_sha256=first['boot_id_sha256'])
            attempted=True
            result=invoke(wbi,1,'wbi')['report']
            if result['pid']!=first['pid']:raise ValueError('WBI process differs from observation')
        elif first['image_mode']!=0:raise ValueError('Unknown retained-image state')
        last=invoke(after,0,'after')['report']
        for key in ('boot_id_sha256','pid','base','bases','current','memory_state','disk_state'):
            if first[key]!=last[key]:raise ValueError('Boot/process/model changed during WBI preparation')
        if last['image_mode']!=0 or not last['runtime_already_ST']:raise ValueError('Retained-image invalidation not confirmed')
        result={'schema':'a7c2-reload-preparation/1','wbi_attempted':attempted,
                'boot_id_sha256':last['boot_id_sha256'],'memory_state':last['memory_state'],'disk_state':last['disk_state'],
                'reload_component_checked':True,'full_files_settings_checked':False,
                'camera_exit_verified':False,'cold_start_verified':False,'restore_verified':False}
        store.event('RELOAD_COMPONENT_CHECKED',**result)
        return result
    except BaseException as error:
        stop(unknown=attempted)
        try:store.event('RELOAD_COMPONENT_STOPPED',wbi_attempted=attempted,error_type=type(error).__name__)
        except BaseException:pass
        raise


def _prepare_on_port(port,archive,directory,*,before,after,wbi):
    """Existing owned port only. Not a full install, exit or cold-start gate."""
    from . import workerinvoke as invoke
    _pair(before,after,wbi)
    # Worst case: two observations plus WBI, including cleanup prechecks. Retain the
    # old session caps/deadline; refuse rather than enlarge or reset them.
    channel=port.channel
    # The prior worker's local 8 MiB cap expires with that invocation. Check
    # the inherited whole-session budget before attaching the next channel.
    invoke.wire.OfflineChannel._check(channel,24*1024*1024)
    requests = 2 * invoke.request_bound('boot') + invoke.request_bound('wbi')
    if channel.calls+requests>channel.request_capacity() or channel.budget.used+24*1024*1024>channel.budget.limit:
        raise ValueError('Insufficient remaining reload subphase budget')
    store=Store(directory);result=None
    def stop(unknown=False):
        port.channel.blocked=True
        if unknown:port.channel._poison();port.unknown=port.owner.unknown=True
    try:
        store.require_space(32*1024*1024)
        result=_prepare(lambda artifact,mode,label:invoke._invoke_on_port(port,artifact,mode,store.path/label,archive),
                        stop,store,before,after,wbi)
        store.put('result.private.json',encoded(result));store.close()
        return result
    except BaseException:
        stop(unknown=bool(result and result['wbi_attempted']))
        raise
    finally:store.close()


def compare_after_boot(before,after,*,expected_state):
    """Compare parsed evidence only; does not establish physical cold start."""
    if expected_state not in ('source','target') or before.get('schema')!='a7c2-reload-preparation/1' or after.get('schema')!='a7c2-boot-observation/1':
        raise ValueError('Separate preparation and new boot observations required')
    if (before.get('reload_component_checked') is not True or before['disk_state']!=expected_state
            or before['boot_id_sha256']==after['boot_id_sha256']
            or after['memory_state']!=expected_state or after['disk_state']!=expected_state
            or after['runtime_already_ST'] is not True or after['image_mode']!=0):
        raise ValueError('New boot identity or loaded target evidence differs')
    return {'boot_id_changed_and_AP_ranges_match':True,'physical_cold_start_confirmed':False,
            'full_files_settings_checked':False,'restore_verified':False}
