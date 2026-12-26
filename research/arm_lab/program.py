"""Pinned program C body on synthetic files; no camera loader or firmware inputs."""
import json
from pathlib import Path

from lutphoto import workercontracts as worker
from . import __main__ as lab

# name, mode, status, phase, worker writes, rollback, final file state, accepted
CASES = (
    ('check',0,0,9,0,0,'source',True),
    ('install',1,0,9,2,0,'target',True),
    ('roundtrip-restore',2,0,9,2,0,'source',True),
    ('restore',2,0,9,2,0,'source',True),
    ('source-hash-mismatch',1,-84,2,0,0,'corrupt',False),
    ('source-size-mismatch',1,-22,1,0,0,'short',False),
    ('invalid-request',1,-22,0,0,0,'source',False),
    ('non-root',1,-13,0,0,0,'source',False),
    ('inode-changed',1,-116,3,0,0,'source',False),
    ('remount-rw-error',1,-13,3,0,0,'source',False),
    ('reopen-hash-changed',1,-84,3,0,0,'corrupt',False),
    ('partial-write-error',1,-5,6,3,0,'source',False),
    ('rollback-error',1,-5,6,2,-5,'partial',False),
    ('readback-error',1,-84,6,4,0,'source',False),
    ('program-fsync-error',1,-5,6,4,0,'source',False),
    ('remount-ro-error',1,-30,9,2,0,'target',False),
    ('cleanup-error',1,0,9,2,0,'target',False),
    ('report-open-error',1,0,9,2,0,'target',False),
    ('short-writes',1,0,9,2,0,'target',True),
    ('write-eintr-three',1,0,9,2,0,'target',True),
    ('write-eintr-four',1,-4,6,3,0,'source',False),
    ('partial-report-error',1,0,9,2,0,'target',False),
    ('report-eintr-four',1,0,9,2,0,'target',False),
)


def fixture(state):
    ap,cp = bytearray(b'A'*256),bytearray(b'C'*256)
    for raw in (ap,cp):raw[64:80]=bytes([2 if state=='target' else 1])*16
    if state=='corrupt':ap[10]=9
    if state=='short':ap=ap[:255]
    if state=='partial':cp[64:71]=b'\x02'*7
    return bytes(ap),bytes(cp)


def metadata():
    before,after=fixture('source'),fixture('target')
    contract={'schema':'a7c2-table-worker-contract/1','sizes':dict.fromkeys(worker.NAMES,256),
              'before':dict(zip(worker.NAMES,map(lab.sha,before))),
              'after':dict(zip(worker.NAMES,map(lab.sha,after))),'window_writes':2}
    header=('static const u8 old_0[]='+worker.cbytes(b'\x01'*16)+',new_0[]='+worker.cbytes(b'\x02'*16)+';\n'
            'static const struct Window windows[]={{64UL,16,1,old_0,new_0},{64UL,16,0,old_0,new_0}};\n'
            'static const u32 window_count=2;static const u64 file_sizes[]={256UL,256UL};\n')
    for label,values in (('original',before),('final',after)):
        header+='static const u8 '+label+'_hashes[2][32]={' + ','.join(worker.cbytes(bytes.fromhex(lab.sha(raw))) for raw in values)+'};\n'
    return header.encode(),contract


def sources(archive):
    if archive is None:raise ValueError('Program lab requires the pinned v2.1 source archive')
    pin,original=worker.load_sources(archive)
    native=original['src/fl23/native/installer.c']
    start=b'static i64 sc(i64 no,i64 a,i64 b,i64 c,i64 d,i64 e,i64 f) {'
    end=b'\nstatic i64 op('
    entry=b'void _init(void)'
    if native.count(start)!=1 or native.count(end)!=1 or native.count(entry)!=1:
        raise ValueError('Exact program test seams differ')
    a,b=native.index(start),native.index(end)
    if a>=b:raise ValueError('Program syscall seam ordering differs')
    adapted=(native[:a]+start[:-2]+b';\n'+native[b:]).replace(entry,b'void run_program(void)')
    header,_=metadata()
    files={'installer.c':adapted,'sha256.h':original['src/fl23/native/sha256.h'],
           'manifest.h':header,'driver.c':(Path(__file__).parent/'program_driver.c').read_bytes(),
           'LICENSE':original['LICENSE']}
    return files,{'commit':pin['commit'],'archive_sha256':pin['archive_sha256'],
        'program_source_sha256':lab.sha(native),'test_source_sha256':{name:lab.sha(raw) for name,raw in files.items()},
        'program_syscall_adapter_replaced':True,'program_entry_renamed':True,
        'camera_source_or_pins_modified':False,'synthetic_manifest':True,
        'mount_and_identity_simulated':True,'stat_layout_adapted':True}


def expected_io(name,writes,phase):
    trace=[2,1] if writes else []
    forward,reverse=(32,0) if writes else (0,0)
    if name in ('partial-write-error','rollback-error'):
        trace=[2,2,-1]+([-2] if name=='partial-write-error' else [])
        forward,reverse=7,32 if name=='partial-write-error' else 0
    elif name in ('readback-error','program-fsync-error'):
        trace=[2,1,-1,-2];forward,reverse=32,32
    elif name=='short-writes':trace=[2,2,2,1,1,1]
    elif name=='write-eintr-three':trace=[2,2,2,2,1]
    elif name=='write-eintr-four':trace=[2,2,2,2,-1,-2];forward,reverse=0,32
    calls=0 if name=='report-open-error' else 35 if name=='short-writes' else 2 if name=='partial-report-error' else 4 if name=='report-eintr-four' else 1
    report_size=0 if name in ('report-open-error','report-eintr-four') else 7 if name=='partial-report-error' else 240
    return {'write_trace':trace,'program_write_calls':len(trace),'report_write_calls':calls,
            'written_bytes':forward,'rollback_bytes':reverse,'rw_calls':int(phase>=3 and name!='check'),
            'ro_calls':int(phase>=3 and name!='check'),'report_bytes':report_size}


def validate(raw,backend):
    if type(raw) is not bytes or not 0<len(raw)<=131072:raise ValueError('Bounded program lab result required')
    data=json.loads(raw)
    if data['schema']!='a7c2-native-program-lab/1' or len(data['cases'])!=len(CASES):
        raise ValueError('Complete program lab cases required')
    if backend in ('linux','docker') and (data['system']!='Linux' or data['architecture']!='aarch64' or data['machine'] not in ('aarch64','arm64')):
        raise ValueError('Actual ARM64 Linux execution required')
    _,contract=metadata();results=[]
    for row,(name,mode,status,phase,writes,rollback,state,accepted) in zip(data['cases'],CASES):
        if (row['name'],row['mode'],row['native_status'],row['phase'],row['writes'],row['rollback'])!=(name,mode,status,phase,writes,rollback):
            raise ValueError('Program native outcome differs')
        if (row['cleanup']!=(-13 if name=='cleanup-error' else 0)
                or row['readonly']!=(-30 if name=='remount-ro-error' else 0)
                or row['mount_readonly'] is not (name!='remount-ro-error') or row['inodes_preserved'] is not True):
            raise ValueError('Program cleanup, readonly or inode outcome differs')
        actual=tuple(bytes.fromhex(row[key]) for key in ('ap_hex','cp_hex'))
        if actual!=fixture(state):raise ValueError('Complete synthetic file readback differs')
        report=bytes.fromhex(row['report_hex']) if row['report_hex'] is not None else b''
        io=expected_io(name,writes,phase)
        if len(report)!=io['report_bytes'] or any(row[key]!=value for key,value in io.items() if key!='report_bytes'):
            raise ValueError('Program write order, retry budget or report length differs')
        if len(report)==240:
            v=worker.PROGRAM.unpack_from(report)
            if (v[3],v[4],v[5],v[6],v[8],v[9])!=(phase,writes,status,rollback,row['readonly'],row['cleanup']):
                raise ValueError('Native report disagrees with harness counters')
        try:worker.validate_program(report,mode,contract)
        except ValueError:
            if accepted:raise
        else:
            if not accepted:raise ValueError('Failed program operation accepted')
        results.append({'case':name,'mode':mode,'native_status':status,'phase':phase,'worker_writes':writes,
            'rollback_status':rollback,'final_files':state,'report_accepted':accepted,
            'cleanup_status':row['cleanup'],'readonly_status':row['readonly'],
            'inodes_preserved':True,'mount_readonly':row['mount_readonly'],**io,
            'file_sha256':dict(zip(worker.NAMES,map(lab.sha,actual))),'expected_outcome_observed':True})
    return {'execution_system':data['system'],'execution_architecture':data['architecture'],
            'execution_machine':data['machine'],'cases':results}
