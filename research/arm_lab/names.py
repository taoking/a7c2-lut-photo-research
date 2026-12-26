"""Fixed name worker on 68 synthetic resources; no camera materials."""
import json
from pathlib import Path
from lutphoto import workercontracts as w, customcontracts as c
from . import __main__ as lab

# name, mode, accepted; faults also have independent complete-file oracles.
CASES=(('check',0,True),('install',1,True),('roundtrip-restore',2,True),
 ('reconstruct-restore',2,True),('cleanup',3,True),('backup-exists',1,False),
 ('stage-exists',1,False),('resource-hash-mismatch',1,False),('non-root',1,False),
 ('ap-mismatch',1,False),('trigger-unlink-error',1,False),('stage-write-error',1,False),
 ('link-error',1,False),('rename-error',1,False),('rollback-error',1,False),
 ('restore-rename-error',2,False),('remount-ro-error',1,False),('report-open-error',1,False),
 ('partial-report',1,False),('short-writes',1,True),('directory-fsync-error',1,False),
 ('stage-fsync-error',1,False))


# status, rollback, phase, staged, linked, committed, restored, removed,
# writes, links, renames. These expectations follow the fixed phase algorithm.
OUTCOMES=(
 (0,0,9,0,0,0,0,0,0,0,0), (0,0,9,68,68,68,0,0,68,68,68),
 (0,0,9,0,0,0,68,0,0,0,68), (0,0,9,68,0,0,68,0,68,0,68),
 (0,0,9,0,0,0,0,68,0,0,0),
 (-17,0,1,0,0,0,0,0,0,0,0), (-17,0,1,0,0,0,0,0,0,0,0),
 (-84,0,1,0,0,0,0,0,0,0,0), (-13,0,0,0,0,0,0,0,0,0,0),
 (-84,0,1,0,0,0,0,0,0,0,0), (-13,0,0,0,0,0,0,0,0,0,0),
 (-5,0,3,0,0,0,0,0,1,0,0), (-5,0,4,68,0,0,0,0,68,1,0),
 (-5,0,5,68,68,1,1,0,68,68,3), (-5,-5,5,68,68,1,0,0,68,68,3),
 (-5,0,6,0,0,0,1,0,0,0,2), (-30,0,9,68,68,68,0,0,68,68,68),
 (0,0,9,68,68,68,0,0,68,68,68), (0,0,9,68,68,68,0,0,68,68,68),
 (0,0,9,68,68,68,0,0,None,68,68), (-5,-5,4,68,68,0,0,0,68,68,0),
 (-5,0,3,0,0,0,0,0,1,0,0))


def fixtures():
    return tuple((raw,c._resource_target(raw,{1:'Astia25%'},'standalone')[1])
                 for raw in (c.synthetic_resource(False),c.synthetic_resource(True)))


def sources(archive):
    pin,original=w.load_sources(archive);native=original['src/looks/native/names.c']
    start=b'static i64 sc(i64 n,i64 a,i64 b,i64 c,i64 d,i64 e,i64 f) {';end=b'\nstatic i64 op('
    if native.count(start)!=1 or native.count(end)!=1 or native.count(b'void _init(void)')!=1:raise ValueError('Name test seams differ')
    adapted=native[:native.index(start)]+start[:-2]+b';\n'+native[native.index(end):]
    adapted=adapted.replace(b'void _init(void)',b'void run_names(void)')
    pairs=fixtures();ids=c.LAYOUTS['standalone'];rows=[];pointers=[]
    for i,name in enumerate(c.RESOURCE_FILES):
        raw,target=pairs[i%2];decoded=c.decode_resource(raw)
        rows.append('{'+json.dumps(name)+','+str(len(raw))+','+w.cbytes(bytes.fromhex(lab.sha(raw)))+','+w.cbytes(bytes.fromhex(lab.sha(target)))+'}')
        pointers.append('{'+','.join(str(decoded['entries'].get(rid,{}).get('pointer',65535)) for rid in ids)+'}')
    header='static const struct Asset assets[]={'+','.join(rows)+'};\nstatic const u32 asset_count=68;\n'
    for key,values in (('after_sizes',[len(pairs[i%2][1]) for i in range(68)]),('old_counts',[2860 if i%2==0 else 2866 for i in range(68)]),('label_ids',ids)):
        header+='static const u32 '+key+'[]={'+','.join(map(str,values))+'};\n'
    header+='static const unsigned short old_pointers[68][6]={'+','.join(pointers)+'};\n'
    header+='static const u8 names[6][64]={'+','.join(w.cbytes(x.encode()+b'\0') for x in ('Astia25%','ST','ST','ST','ST','ST'))+'};\n'
    header+='static const u32 selected_mask=1,original_uid=57285,original_gid=1000;static const u64 ap_size=256;\nstatic const char backup_prefix[]="/usr/share/app/.a7c2-lut-own-";\n'
    for label,ch in (('plain',b'A'),('named',b'B')):header+='static const u8 ap_'+label+'_hash[32]='+w.cbytes(bytes.fromhex(lab.sha(ch*256)))+';\n'
    fixture=''
    for i,pair in enumerate(pairs):
        for j,raw in enumerate(pair):fixture+=f'static const u8 own_{i}_{j}[]='+w.cbytes(raw)+';\n'
    files={'names.c':adapted,'sha256.h':original['src/fl23/native/sha256.h'],'manifest.h':header.encode(),
           'fixture.h':fixture.encode(),'driver.c':Path(__file__).with_name('names_driver.c').read_bytes(),'LICENSE':original['LICENSE']}
    return files,{'commit':pin['commit'],'archive_sha256':pin['archive_sha256'],'names_source_sha256':lab.sha(native),
                 'test_source_sha256':{n:lab.sha(raw) for n,raw in files.items()},'camera_source_or_pins_modified':False,
                 'synthetic_manifest':True,'mount_and_identity_simulated':True,'stat_layout_adapted':True,
                 'name_syscall_adapter_replaced':True,'name_entry_renamed':True}


def validate(raw,backend):
    if type(raw) is not bytes or not 0<len(raw)<=1024*1024:raise ValueError('Bounded name result required')
    d=json.loads(raw)
    if d['schema']!='a7c2-native-names-lab/1' or len(d['cases'])!=len(CASES):raise ValueError('Complete name cases required')
    if backend in ('linux','docker') and (d['system']!='Linux' or d['architecture']!='aarch64' or d['machine'] not in ('aarch64','arm64')):raise ValueError('Actual ARM64 Linux execution required')
    pairs=fixtures();contract={'count':68,'AP':lab.sha(b'A'*256),'target_AP':lab.sha(b'B'*256)};results=[]
    target_cases={'install','cleanup','remount-ro-error','report-open-error','partial-report','short-writes'}
    for row,(name,mode,accepted),outcome in zip(d['cases'],CASES,OUTCOMES):
        if (row['name'],row['mode'])!=(name,mode):raise ValueError('Name case ordering differs')
        expected=list(outcome)
        if name=='short-writes':expected[8]=34*sum((len(pair[1])+126)//127 for pair in pairs)
        if tuple(row[k] for k in ('status','rollback','phase','staged','linked','committed','restored','removed','writes','links','renames'))!=tuple(expected):raise ValueError('Name native phase or I/O counts differ')
        report=bytes.fromhex(row['report_hex']) if row['report_hex'] is not None else b''
        if len(report)==136:
            v=w.NAMES_REPORT.unpack(report)
            if (v[3],v[5],v[6],*v[12:17])!=(row['phase'],row['status'],row['rollback'],row['staged'],row['linked'],row['committed'],row['restored'],row['removed']):raise ValueError('Name report disagrees with counters')
        try:w.validate_names(report,mode,contract)
        except ValueError:
            if accepted:raise
        else:
            if not accepted:raise ValueError('Name fault accepted')
        if len(row['resources'])!=68:raise ValueError('Full resource inventory required')
        for i,item in enumerate(row['resources']):
            state=int(name in target_cases or name=='rollback-error' and i==0 or name=='restore-rename-error' and i>0)
            source,target=pairs[i%2];expected=(source,target)[state]
            if name=='resource-hash-mismatch' and i==0:expected=b'X'+source[1:]
            if item['actual']!=lab.sha(expected):raise ValueError('Complete resource differs')
            backup_present=(name in ('install','remount-ro-error','report-open-error','partial-report','short-writes','rollback-error','directory-fsync-error') or name=='restore-rename-error' and i>0 or name=='backup-exists' and i==0)
            if item['backup']!=(lab.sha(source) if backup_present else None):raise ValueError('Retained backup differs')
            if item['stage']!=(lab.sha(source) if name=='stage-exists' and i==0 else None):raise ValueError('Unexpected stage residue')
        if row['mount_readonly'] is not (name!='remount-ro-error'):raise ValueError('Mount state differs')
        if row['ap_sha256']!=(lab.sha(b'X'*256) if name=='ap-mismatch' else contract['target_AP' if mode==3 else 'AP']):raise ValueError('AP changed')
        if name=='install' and row['old_inode_links']!=68:raise ValueError('Original inodes not preserved by links')
        if name=='roundtrip-restore' and row['restored_inodes']!=68:raise ValueError('Restore did not reuse original inodes')
        expected_length=0 if name=='report-open-error' else 7 if name=='partial-report' else 136
        if len(report)!=expected_length:raise ValueError('Report extent differs')
        results.append({**{k:v for k,v in row.items() if k!='report_hex'},'report_bytes':len(report),
                        'report_accepted':accepted,'expected_outcome_observed':True})
    return {'execution_system':d['system'],'execution_machine':d['machine'],'execution_architecture':d['architecture'],'cases':results}
