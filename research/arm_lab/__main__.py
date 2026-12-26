"""Execute synthetic native C tests on the host or isolated ARM64 Linux.

Native syscall adapters and entry names are replaced only in temporary test
sources. Program/name tests require a fully verified pinned source archive. Camera builds, pins and production code stay intact.
No firmware input, USB backend, image pull or device passthrough is supported.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import tempfile

from lutphoto import customhost, runtimeobserve
from lutphoto.io import write_bytes_new

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CASES = (
    ('success',0,True,1), ('mem-open-error',-13,False,1), ('guard-mismatch',-84,False,1),
    ('guard-short-read',-5,False,1), ('current-changed',-84,False,1), ('array-changed',-84,False,1),
    ('non-st',0,True,1), ('non-root',-22,False,1), ('maps-read-error',-5,False,1),
    ('array-read-error',-5,False,1), ('report-open-error',0,False,0),
    ('short-report-writes',0,True,36), ('report-eintr-three',0,True,4),
    ('report-eintr-four',0,False,4), ('report-zero-write',0,False,1),
    ('partial-report-error',0,False,2), ('probe-unlink-error',-22,False,1),
)


class Unavailable(RuntimeError):
    def __init__(self, reason, checks=None):
        super().__init__(reason)
        self.checks = checks


def docker_engine():
    """Read-only engine check; never publish raw diagnostics or change permissions."""
    docker = shutil.which('docker')
    if docker is None:raise Unavailable('docker_client_unavailable')
    try:
        status = subprocess.run([docker,'version','--format','{{.Server.Os}}/{{.Server.Arch}}'],
                                capture_output=True,timeout=20)
    except PermissionError:
        raise Unavailable('docker_access_denied') from None
    except subprocess.TimeoutExpired:
        raise Unavailable('docker_engine_check_timeout') from None
    except OSError:
        raise Unavailable('docker_client_execution_failed') from None
    if status.returncode:
        error = status.stderr.lower()
        if b'permission denied' in error or b'operation not permitted' in error:
            raise Unavailable('docker_access_denied')
        raise Unavailable('docker_engine_unavailable')
    if status.stdout.strip()!=b'linux/arm64':
        raise Unavailable('native_arm64_linux_docker_engine_required')
    return docker


def preflight(backend):
    """Check all prerequisites without compiling, building or starting containers."""
    if backend not in ('host','linux','docker'):raise ValueError('Choose host, linux or docker')
    checks = []
    def record(name, reason=None):
        checks.append({'check':name,'status':'blocked' if reason else 'ready','reason':reason})
    if backend=='linux':
        native = platform.system()=='Linux' and platform.machine() in ('aarch64','arm64')
        record('native_arm64_linux_host',None if native else 'native_arm64_linux_host_required')
    if backend=='docker':
        try:docker_engine()
        except Unavailable as error:record('docker_engine',str(error))
        else:record('docker_engine')
        try:command = customhost.compiler_command('zig')
        except ValueError:record('compiler','audited_zig_0_13_0_version_required')
        else:record('compiler',None if command else 'audited_zig_0_13_0_unavailable')
    else:
        record('compiler',None if shutil.which('clang') else 'host_clang_unavailable')
    # Ready means prerequisites were found, not that compilation/execution passed.
    return {'schema':'a7c2-observer-lab-preflight/1','backend':backend,
            'status':'blocked' if any(row['status']=='blocked' for row in checks) else 'ready',
            'checks':checks,'native_C_body_executed':False,'aarch64_linux_test_executed':False,
            'production_camera_ELF_executed':False,'real_camera_io':False,'qemu_executed':False,
            'device_write_authorized':False,'J5_accepted':False}


def sha(raw):return hashlib.sha256(raw).hexdigest()


def sources():
    probe = (ROOT/'.upstream/a7c2_fl23_preview/native/probe.c').read_bytes()
    pin = json.loads((ROOT/'research/upstream-runtime-binding.lock.json').read_bytes())
    spec = pin['files']['src/fl23/native/probe.c']
    if len(probe)!=spec['bytes'] or sha(probe)!=spec['sha256']:
        raise ValueError('Pinned probe differs; no test-source transformation permitted')
    native = runtimeobserve.SOURCE.read_bytes()
    start = b'static i64 sc(i64 no,i64 a,i64 b,i64 c,i64 d,i64 e,i64 f) {'
    end = b'\nstatic i64 op('
    if probe.count(start)!=1 or probe.count(end)!=1 or native.count(b'void _init(void)')!=1:
        raise ValueError('Exact test source seams differ')
    a,b = probe.index(start),probe.index(end)
    if a>=b:raise ValueError('Probe syscall seam ordering differs')
    adapted = probe[:a]+start[:-2]+b';\n'+probe[b:]
    observer = native.replace(b'void _init(void)',b'void run_observer(void)')
    header = ('struct Guard {u64 offset;u32 length;const u8 *code;};\n'
              'struct Target {u32 index,value;};\n')
    for i in range(12):header += f'static const u8 guard_{i}[]={{{i+1}}};\n'
    header += 'static const struct Guard guards[]={' + ','.join(f'{{{0x100+i},1,guard_{i}}}' for i in range(12)) + '};\n'
    header += ('static const u32 guard_count=12,target_count=1,observation_slot=1;\n'
               'static const struct Target targets[]={{10,0}};\n'
               'static const u8 observation_nonce[32]={' + ','.join(['171']*32) + '};\n')
    files = {'probe.c':adapted,'observer.c':observer,'manifest.h':header.encode(),
             'driver.c':(HERE/'driver.c').read_bytes()}
    provenance = {'probe_source_sha256':sha(probe),'observer_source_sha256':sha(native),
                  'test_source_sha256':{name:sha(raw) for name,raw in files.items()},
                  'probe_syscall_adapter_replaced':True,'observer_entry_renamed':True,
                  'camera_source_or_pins_modified':False,'synthetic_manifest':True}
    return files,provenance


def contract():
    # Synthetic parsing contract; never fed into camera builders or execution.
    return {'schema':'a7c2-runtime-observer/1','slot':1,'index':10,'key':0x02cf0cd0,
            'target':0,'report_bytes':248,'nonce':'ab'*32,'AP_sha256':'11'*32,
            'CP_sha256':'22'*32,'header_sha256':'33'*32,'observer_source_sha256':'44'*32,
            'probe_source_sha256':'55'*32,'native_state_writes':False}


def validate(raw, backend):
    if type(raw) is not bytes or not 0<len(raw)<=65536:raise ValueError('Bounded lab response required')
    data = json.loads(raw)
    if data['schema']!='a7c2-native-observer-lab/1' or len(data['cases'])!=len(CASES):
        raise ValueError('Complete native lab result required')
    if backend in ('docker','linux') and (data['system']!='Linux' or data['architecture']!='aarch64'
                             or data['machine'] not in ('aarch64','arm64')):
        raise ValueError('Actual ARM64 Linux execution required')
    results = []
    for row,(name,status,accepted,writes) in zip(data['cases'],CASES):
        if (row['name'],row['native_status'],row['result_write_calls'])!=(name,status,writes):
            raise ValueError('Native fault result differs from expected behavior')
        blobs = [bytes.fromhex(row[key]) if row[key] is not None else b'' for key in ('observer_hex','probe_hex')]
        try:report = runtimeobserve.parse_reports(*blobs,contract())
        except ValueError:
            if accepted:raise
        else:
            if not accepted or report['runtime_already_ST']!=(name!='non-st'):
                raise ValueError('Unexpected observer acceptance or ST eligibility')
        results.append({'case':name,'native_status':status,'report_accepted':accepted,
                        'already_ST':name!='non-st' if accepted else None,
                        'observer_bytes':len(blobs[0]),'probe_bytes':len(blobs[1]),
                        'result_write_calls':writes,'expected_outcome_observed':True})
    return {'execution_system':data['system'],'execution_architecture':data['architecture'],
            'execution_machine':data['machine'],'cases':results}


def inspect_linux(raw):
    if (not 64<=len(raw)<=4*1024*1024 or raw[:7]!=b'\x7fELF\x02\x01\x01'
            or struct.unpack_from('<HH',raw,16)!=(2,183)):
        raise ValueError('Bounded static AArch64 ELF executable required')
    offset = struct.unpack_from('<Q',raw,32)[0]
    size,count = struct.unpack_from('<HH',raw,54)
    if size!=56 or not 1<=count<=32 or offset+size*count>len(raw):raise ValueError('Invalid ELF load headers')
    kinds = [struct.unpack_from('<I',raw,offset+i*size)[0] for i in range(count)]
    if 1 not in kinds or 2 in kinds or 3 in kinds:raise ValueError('No dynamic dependencies allowed in scratch image')
    return {'sha256':sha(raw),'bytes':len(raw),'elf_machine':183,'static_executable':True}


def compile_lab(folder, files, backend):
    for name,raw in files.items():(folder/name).write_bytes(raw)
    if backend in ('host','linux'):
        compiler = shutil.which('clang')
        if compiler is None:raise Unavailable('host_clang_unavailable')
        command = [compiler]
    else:
        command = customhost.compiler_command('zig')
        if command is None:raise Unavailable('audited_zig_0_13_0_unavailable')
        command += ['cc','-target','aarch64-linux-musl','-static']
    env = os.environ.copy()
    env.update(ZIG_GLOBAL_CACHE_DIR=str(folder/'global-cache'),ZIG_LOCAL_CACHE_DIR=str(folder/'local-cache'))
    args = ['-std=c11','-O2','-Wall','-Wextra','-Werror','-DPATCH_MANIFEST="manifest.h"',
            str(folder/'driver.c'),'-o',str(folder/'observer-lab')]
    result = subprocess.run(command+args,env=env,capture_output=True,timeout=120)
    if result.returncode:raise RuntimeError('C lab compilation failed: '+result.stderr.decode(errors='replace')[:2000])
    raw = (folder/'observer-lab').read_bytes()
    return inspect_linux(raw) if backend=='docker' else {'sha256':sha(raw),'bytes':len(raw),'static_executable':False}


def container_create_command(docker, image):
    if not re.fullmatch(r'sha256:[0-9a-f]{64}',image):raise ValueError('Fresh built image ID required')
    return [docker,'create','--platform','linux/arm64','--network','none','--read-only',
            '--cap-drop','ALL','--security-opt','no-new-privileges','--user','65534:65534',
            '--pids-limit','16','--memory','128m','--cpus','1','--ulimit','nofile=64:64',
            '--tmpfs','/tmp:rw,noexec,nosuid,nodev,size=8m,mode=1777',image]


def execute_docker(folder):
    # Recheck access after compilation; readiness can change between the two.
    docker = docker_engine()
    # Send only synthetic binary/license files, never the checkout or backups.
    context = folder/'context';context.mkdir()
    shutil.copyfile(folder/'observer-lab',context/'observer-lab');os.chmod(context/'observer-lab',0o755)
    shutil.copyfile(HERE/'Dockerfile',context/'Dockerfile')
    license_path = folder/'LICENSE'
    shutil.copyfile(license_path if license_path.exists() else
                    ROOT/'lutphoto/_vendor/sonycontracts/LICENSE.txt',context/'LICENSE')
    (context/'NOTICE').write_text('QAQLeonard / A7C II FL2/FL3 preview contributors.\n'
        'Pinned native C with synthetic syscall adapter; not a camera plugin.\n')
    iid = folder/'image-id'
    built = subprocess.run([docker,'build','--network=none','--platform=linux/arm64',
                            '--pull=false','--iidfile',str(iid),str(context)],capture_output=True,timeout=60)
    if built.returncode:raise RuntimeError('Isolated scratch image build failed')
    image = iid.read_text().strip()
    created = subprocess.run(container_create_command(docker,image),capture_output=True,timeout=20)
    if created.returncode:raise RuntimeError('Isolated test container creation failed')
    cid = created.stdout.decode().strip()
    if not re.fullmatch(r'[0-9a-f]{64}',cid):raise RuntimeError('Invalid created test container ID')
    try:
        ran = subprocess.run([docker,'start','--attach',cid],capture_output=True,timeout=30)
        if ran.returncode:raise RuntimeError('ARM64 Linux lab process failed')
        inspected = subprocess.run([docker,'inspect','--format','{{.State.ExitCode}}',cid],
                                   capture_output=True,timeout=10)
        if inspected.returncode or inspected.stdout.strip()!=b'0':raise RuntimeError('Container did not exit successfully')
        return ran.stdout,image
    finally:
        removed = subprocess.run([docker,'rm','--force',cid],capture_output=True,timeout=15)
        if removed.returncode:raise RuntimeError('Test container removal unconfirmed')


def run(backend, *, suite='observer', archive=None):
    if suite not in ('observer','program','names'):raise ValueError('Unknown native test suite')
    if suite in ('program','names') and archive is None:raise ValueError('Pinned worker source archive required')
    if suite=='observer' and archive is not None:raise ValueError('Observer does not use an archive')
    ready = preflight(backend)
    if ready['status']=='blocked':
        reasons = [row['reason'] for row in ready['checks'] if row['status']=='blocked']
        raise Unavailable(reasons[0],ready['checks'])
    if suite in ('program','names'):
        from . import program, names
        module = program if suite=='program' else names
        files,provenance = module.sources(archive)
        validator = module.validate
    else:
        files,provenance = sources()
        validator = validate
    with tempfile.TemporaryDirectory(prefix='a7c2-observer-build-') as temp:
        folder = Path(temp);binary = compile_lab(folder,files,backend)
        image = None
        if backend=='docker':raw,image = execute_docker(folder)
        else:
            ran = subprocess.run([str(folder/'observer-lab')],capture_output=True,timeout=30)
            if ran.returncode:raise RuntimeError('Host C lab process failed: '+ran.stderr.decode(errors='replace')[:2000])
            raw = ran.stdout
        checked = validator(raw,backend)
    return {'schema':f'a7c2-{suite}-lab-check/1','backend':backend,'status':'passed',
            **checked,'provenance':provenance,'binary':binary,'container_image':image,
            'native_C_body_executed':True,'aarch64_linux_test_executed':backend in ('linux','docker'),
            'production_camera_ELF_executed':False,'real_camera_io':False,'qemu_executed':False,
            'device_write_authorized':False,'J5_accepted':False}


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m research.arm_lab',description=__doc__)
    parser.add_argument('--backend',choices=('host','linux','docker'),required=True)
    parser.add_argument('--suite',choices=('observer','program','names'),default='observer')
    parser.add_argument('--archive',type=Path,help='Pinned v2.1 source archive; required for worker execution')
    parser.add_argument('--check',action='store_true',help='Check prerequisites only; does not compile or execute tests')
    parser.add_argument('--output',type=Path,help='New public JSON result; never overwrites')
    args = parser.parse_args(argv)
    if args.output is not None and (args.output.exists() or args.output.is_symlink()):parser.error('Output already exists')
    if args.suite in ('program','names') and not args.check and args.archive is None:parser.error('Worker suite requires --archive')
    if args.suite=='observer' and args.archive is not None:parser.error('--archive is only valid for worker suites')
    try:
        result = preflight(args.backend) if args.check else (run(args.backend) if args.suite=='observer'
                    else run(args.backend,suite=args.suite,archive=args.archive))
        if args.suite in ('program','names'):
            result['suite']=args.suite
            if args.check:result['source_archive_checked']=False
        code = 2 if result['status']=='blocked' else 0
    except Unavailable as error:
        result = {'schema':f'a7c2-{args.suite}-lab-check/1','backend':args.backend,'status':'blocked',
                  'reason':str(error),'native_C_body_executed':False,
                  'aarch64_linux_test_executed':False,'production_camera_ELF_executed':False,
                  'qemu_executed':False,
                  'real_camera_io':False,'device_write_authorized':False,'J5_accepted':False};code = 2
        if error.checks is not None:result['checks'] = error.checks
    raw = (json.dumps(result,ensure_ascii=False,indent=2)+'\n').encode()
    if args.output is not None:write_bytes_new(args.output,raw)
    print(raw.decode(),end='')
    return code


if __name__=='__main__':raise SystemExit(main())
