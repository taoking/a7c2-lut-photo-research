"""Native C body, parser and lab isolation tests; no Docker/USB in this suite."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from research.arm_lab import __main__ as lab


class NativeLabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which('clang') is None:raise unittest.SkipTest('Host C compiler unavailable')
        cls.temp = tempfile.TemporaryDirectory(prefix='a7c2-native-lab-test-')
        cls.addClassCleanup(cls.temp.cleanup);cls.folder = Path(cls.temp.name)
        cls.files,cls.provenance = lab.sources()
        cls.binary = lab.compile_lab(cls.folder,cls.files,'host')
        ran = subprocess.run([str(cls.folder/'observer-lab')],capture_output=True,timeout=30,check=True)
        cls.raw,cls.data = ran.stdout,json.loads(ran.stdout)

    def test_all_native_faults_and_real_file_short_writes_use_production_parser(self):
        result = lab.validate(self.raw,'host')
        self.assertEqual(len(result['cases']),17)
        accepted = [row['case'] for row in result['cases'] if row['report_accepted']]
        self.assertEqual(accepted,['success','non-st','short-report-writes','report-eintr-three'])
        rows = {row['case']:row for row in result['cases']}
        self.assertFalse(rows['non-st']['already_ST'])
        self.assertEqual(rows['partial-report-error']['observer_bytes'],7)
        self.assertEqual(rows['report-eintr-four']['observer_bytes'],0)
        self.assertEqual(rows['short-report-writes']['result_write_calls'],36)

    def test_missing_reordered_corrupted_or_unexpectedly_accepted_cases_reject(self):
        variants = []
        value = deepcopy(self.data);value['cases'].pop();variants.append(value)
        value = deepcopy(self.data);value['cases'].reverse();variants.append(value)
        value = deepcopy(self.data);value['cases'][0]['observer_hex']='00';variants.append(value)
        value = deepcopy(self.data);value['cases'][1]['observer_hex']=value['cases'][0]['observer_hex']
        value['cases'][1]['probe_hex']=value['cases'][0]['probe_hex'];variants.append(value)
        value = deepcopy(self.data);value['cases'][0]['result_write_calls']=2;variants.append(value)
        for data in variants:
            with self.assertRaises(ValueError):lab.validate(json.dumps(data).encode(),'host')

    def test_host_result_cannot_be_promoted_to_linux_result(self):
        for system,architecture in (('Darwin','aarch64'),('Linux','other')):
            data = {**self.data,'system':system,'architecture':architecture}
            for backend in ('linux','docker'):
                with self.assertRaises(ValueError):lab.validate(json.dumps(data).encode(),backend)

    def test_ndebug_preserves_fixture_io_cleanup_and_all_fault_results(self):
        files = {**self.files,'driver.c':b'#define NDEBUG 1\n'+self.files['driver.c']}
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            lab.compile_lab(folder,files,'host')
            ran = subprocess.run([str(folder/'observer-lab')],capture_output=True,timeout=30,check=True)
        self.assertEqual(lab.validate(ran.stdout,'host'),lab.validate(self.raw,'host'))

    def test_ndebug_does_not_remove_adapter_boundary_checks(self):
        # Fail before creating fixtures: an unexpected native path must remain fatal.
        driver = self.files['driver.c'].replace(b'int main(void) {',
            b'int main(void) { int kind=0; (void)local_path("unexpected", &kind);')
        files = {**self.files,'driver.c':b'#define NDEBUG 1\n'+driver}
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            lab.compile_lab(folder,files,'host')
            ran = subprocess.run([str(folder/'observer-lab')],capture_output=True,timeout=30)
        self.assertNotEqual(ran.returncode,0)
        self.assertEqual(ran.stdout,b'')
        self.assertIn(b'lab check failed',ran.stderr)
        self.assertIn(b'unexpected native path',ran.stderr)

    def test_only_two_source_seams_change_and_pinned_probe_cannot_be_replaced(self):
        original = (lab.ROOT/'.upstream/a7c2_fl23_preview/native/probe.c').read_bytes()
        marker = original.index(b'\nstatic i64 op(')
        self.assertEqual(self.files['probe.c'].split(b'\nstatic i64 op(',1)[1],original[marker:].split(b'\nstatic i64 op(',1)[1])
        native = lab.runtimeobserve.SOURCE.read_bytes()
        self.assertEqual(self.files['observer.c'].replace(b'void run_observer(void)',b'void _init(void)'),native)
        self.assertEqual(lab.sha(original),self.provenance['probe_source_sha256'])
        real = Path.read_bytes
        def changed(path):
            raw = real(path)
            return raw+b'bad' if path.name=='probe.c' else raw
        with patch.object(Path,'read_bytes',changed),self.assertRaisesRegex(ValueError,'Pinned probe'):
            lab.sources()


class LabBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def test_real_zig_optimized_cross_compile_produces_static_arm64_elf(self):
        if lab.customhost.compiler_command('zig') is None:
            self.skipTest('Pinned Zig unavailable; no Docker needed for compilation')
        files,_ = lab.sources()
        binary = lab.compile_lab(self.folder,files,'docker')
        self.assertEqual(binary['elf_machine'],183)
        self.assertTrue(binary['static_executable'])

    def test_static_linux_elf_rejects_wrong_machine_interpreter_or_truncation(self):
        raw = bytearray(120);raw[:7]=b'\x7fELF\x02\x01\x01'
        struct.pack_into('<HH',raw,16,2,183);struct.pack_into('<Q',raw,32,64)
        struct.pack_into('<HH',raw,54,56,1);struct.pack_into('<I',raw,64,1)
        self.assertTrue(lab.inspect_linux(bytes(raw))['static_executable'])
        for at,fmt,value in ((18,'H',62),(64,'I',3),(64,'I',2),(32,'Q',1000),(56,'H',99)):
            bad = bytearray(raw);struct.pack_into('<'+fmt,bad,at,value)
            with self.assertRaises(ValueError):lab.inspect_linux(bytes(bad))
        with self.assertRaises(ValueError):lab.inspect_linux(bytes(raw[:63]))

    def test_container_has_no_host_mount_device_network_or_privileged_capability(self):
        command = lab.container_create_command('docker','sha256:'+'a'*64)
        self.assertNotIn('--privileged',command)
        self.assertFalse(any(x in command for x in ('--device','--mount','--volume','-v','--network=host')))
        for key,value in (('--network','none'),('--cap-drop','ALL'),('--user','65534:65534'),
                          ('--security-opt','no-new-privileges')):
            self.assertEqual(command[command.index(key)+1],value)
        self.assertIn('--read-only',command)
        self.assertEqual(command[-1],'sha256:'+'a'*64)
        for image in ('latest','own:tag','--privileged','sha256:bad'):
            with self.assertRaises(ValueError):lab.container_create_command('docker',image)

    def test_container_timeout_removes_only_fresh_created_container_without_replay(self):
        (self.folder/'observer-lab').write_bytes(b'own synthetic executable')
        image,cid = 'sha256:'+'a'*64,'b'*64;calls = []
        def run(args,**kwargs):
            calls.append(args)
            if args[1]=='version':return SimpleNamespace(returncode=0,stdout=b'linux/arm64\n')
            if args[1]=='build':
                (self.folder/'image-id').write_text(image)
                return SimpleNamespace(returncode=0)
            if args[1]=='create':return SimpleNamespace(returncode=0,stdout=cid.encode())
            if args[1]=='start':raise subprocess.TimeoutExpired(args,30)
            if args[1]=='rm':return SimpleNamespace(returncode=0)
            self.fail('Unexpected Docker call')
        with patch.object(lab.shutil,'which',return_value='docker'),patch.object(lab.subprocess,'run',side_effect=run):
            with self.assertRaises(subprocess.TimeoutExpired):lab.execute_docker(self.folder)
        self.assertEqual([x[1] for x in calls],['version','build','create','start','rm'])
        self.assertEqual(calls[-1],['docker','rm','--force',cid])
        self.assertEqual(set(p.name for p in (self.folder/'context').iterdir()),{'observer-lab','Dockerfile','LICENSE','NOTICE'})

    def test_missing_engine_never_builds_creates_or_starts_container(self):
        with patch.object(lab.shutil,'which',return_value='docker'),patch.object(lab.subprocess,'run',
                return_value=SimpleNamespace(returncode=1,stdout=b'',stderr=b'Cannot connect')) as run:
            with self.assertRaises(lab.Unavailable):lab.execute_docker(self.folder)
        self.assertEqual(run.call_count,1)
        self.assertFalse((self.folder/'context').exists())

    def test_missing_compiler_records_blocked_not_passed_and_never_overwrites(self):
        output = self.folder/'blocked.json'
        with patch.object(lab.customhost,'compiler_command',return_value=None),\
                patch.object(lab,'docker_engine',return_value='docker'),patch('builtins.print'):
            self.assertEqual(lab.main(['--backend','docker','--output',str(output)]),2)
        result = json.loads(output.read_bytes())
        self.assertEqual(result['status'],'blocked');self.assertFalse(result['aarch64_linux_test_executed'])
        old = output.read_bytes()
        with self.assertRaises(SystemExit):lab.main(['--backend','host','--output',str(output)])
        self.assertEqual(output.read_bytes(),old)

    def test_linux_backend_checks_environment_before_compiler_or_execution(self):
        with patch.object(lab.platform,'system',return_value='Darwin'),patch.object(lab,'compile_lab') as compile:
            with self.assertRaises(lab.Unavailable):lab.run('linux')
        compile.assert_not_called()


class LabPreflightTests(unittest.TestCase):
    def test_access_denial_and_missing_compiler_are_both_reported_without_private_diagnostics(self):
        with patch.object(lab.shutil,'which',return_value='docker'),\
                patch.object(lab.subprocess,'run',return_value=SimpleNamespace(
                    returncode=1,stdout=b'',stderr=b'permission denied: /Users/private/.docker/run/docker.sock')),\
                patch.object(lab.customhost,'compiler_command',return_value=None):
            result = lab.preflight('docker')
        self.assertEqual(result['status'],'blocked')
        self.assertEqual([row['reason'] for row in result['checks']],
                         ['docker_access_denied','audited_zig_0_13_0_unavailable'])
        self.assertNotIn('/Users/',json.dumps(result))
        self.assertFalse(result['aarch64_linux_test_executed'])

    def test_engine_failures_have_distinct_reasons_without_build_or_retry(self):
        variants = [
            (SimpleNamespace(returncode=1,stdout=b'',stderr=b'operation not permitted'),'docker_access_denied'),
            (SimpleNamespace(returncode=1,stdout=b'',stderr=b'Cannot connect'),'docker_engine_unavailable'),
            (SimpleNamespace(returncode=0,stdout=b'linux/amd64'),'native_arm64_linux_docker_engine_required'),
            (SimpleNamespace(returncode=0,stdout=b'windows/arm64'),'native_arm64_linux_docker_engine_required'),
            (subprocess.TimeoutExpired('docker',20),'docker_engine_check_timeout'),
            (PermissionError('private path'),'docker_access_denied'),
            (FileNotFoundError('private path'),'docker_client_execution_failed'),
        ]
        for outcome,reason in variants:
            with self.subTest(reason=reason),patch.object(lab.shutil,'which',return_value='docker'),\
                    patch.object(lab.subprocess,'run') as run:
                if isinstance(outcome,Exception):run.side_effect=outcome
                else:run.return_value=outcome
                with self.assertRaisesRegex(lab.Unavailable,'^'+reason+'$'):lab.docker_engine()
                run.assert_called_once_with(['docker','version','--format','{{.Server.Os}}/{{.Server.Arch}}'],
                                            capture_output=True,timeout=20)

    def test_missing_client_never_launches_process(self):
        with patch.object(lab.shutil,'which',return_value=None),patch.object(lab.subprocess,'run') as run:
            with self.assertRaisesRegex(lab.Unavailable,'docker_client_unavailable'):lab.docker_engine()
        run.assert_not_called()

    def test_ready_check_does_not_compile_execute_or_claim_test_passed(self):
        with patch.object(lab.shutil,'which',return_value='docker'),\
                patch.object(lab.customhost,'compiler_command',return_value=['python','-m','ziglang']),\
                patch.object(lab.subprocess,'run',return_value=SimpleNamespace(
                    returncode=0,stdout=b'linux/arm64\n')) as run,\
                patch.object(lab,'compile_lab') as compile,patch.object(lab,'execute_docker') as execute:
            result = lab.preflight('docker')
        self.assertEqual(result['status'],'ready')
        self.assertEqual(run.call_count,1)
        compile.assert_not_called();execute.assert_not_called()
        for key in ('native_C_body_executed','aarch64_linux_test_executed',
                    'production_camera_ELF_executed','real_camera_io','J5_accepted'):
            self.assertIs(result[key],False)

    def test_denied_engine_stops_run_before_source_preparation_or_compilation(self):
        with patch.object(lab,'docker_engine',side_effect=lab.Unavailable('docker_access_denied')),\
                patch.object(lab.customhost,'compiler_command',return_value=['python','-m','ziglang']),\
                patch.object(lab,'sources') as sources,patch.object(lab,'compile_lab') as compile,\
                patch.object(lab,'execute_docker') as execute:
            with self.assertRaises(lab.Unavailable) as caught:lab.run('docker')
        self.assertEqual(caught.exception.checks[0]['reason'],'docker_access_denied')
        sources.assert_not_called();compile.assert_not_called();execute.assert_not_called()

    def test_wrong_compiler_version_remains_blocked(self):
        with patch.object(lab,'docker_engine',return_value='docker'),\
                patch.object(lab.customhost,'compiler_command',side_effect=ValueError('Not pinned')):
            result = lab.preflight('docker')
        self.assertEqual(result['status'],'blocked')
        self.assertEqual(result['checks'][1]['reason'],'audited_zig_0_13_0_version_required')

    def test_check_cli_has_separate_schema_and_never_overwrites_or_follows_dangling_link(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp);output = folder/'check.json'
            with patch.object(lab.shutil,'which',return_value='clang'),\
                    patch.object(lab,'run') as run,patch('builtins.print'):
                self.assertEqual(lab.main(['--backend','host','--check','--output',str(output)]),0)
            run.assert_not_called()
            result = json.loads(output.read_bytes());old = output.read_bytes()
            self.assertEqual(result['schema'],'a7c2-observer-lab-preflight/1')
            self.assertEqual(result['status'],'ready')
            for path in (output,folder/'link.json'):
                if path!=output:path.symlink_to(folder/'absent.json')
                with self.assertRaises(SystemExit),patch.object(lab,'preflight') as check:
                    lab.main(['--backend','host','--check','--output',str(path)])
                check.assert_not_called()
            self.assertEqual(output.read_bytes(),old)
            self.assertFalse((folder/'absent.json').exists())

    def test_check_cli_blocked_exit_is_not_successful_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)/'blocked.json'
            with patch.object(lab,'docker_engine',side_effect=lab.Unavailable('docker_access_denied')),\
                    patch.object(lab.customhost,'compiler_command',return_value=None),patch('builtins.print'):
                code = lab.main(['--backend','docker','--check','--output',str(output)])
            self.assertEqual(code,2)
            result = json.loads(output.read_bytes())
            self.assertEqual(result['status'],'blocked')
            self.assertEqual(len(result['checks']),2)
            self.assertFalse(result['native_C_body_executed'])


if __name__=='__main__':unittest.main()
