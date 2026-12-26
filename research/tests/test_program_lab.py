"""Synthetic native program worker tests. No USB, mounts or Docker execution."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from research.arm_lab import __main__ as lab, program

ARCHIVE=Path(os.environ.get('A7C2_PROGRAM_LAB_ARCHIVE',str(lab.ROOT/'research/materials/upstream-v2.1-audit/a7c2-tools-2.1.zip')))

class ProgramNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ARCHIVE.exists() or not shutil.which('clang'):
            raise unittest.SkipTest('Pinned archive and host clang required')
        cls.files,cls.provenance=program.sources(ARCHIVE)
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);lab.compile_lab(folder,cls.files,'host')
            ran=subprocess.run([str(folder/'observer-lab')],capture_output=True,timeout=30,check=True)
        cls.raw=ran.stdout;cls.data=json.loads(cls.raw)

    def test_all_cases_and_failed_rollback_are_checked_against_complete_files(self):
        result=program.validate(self.raw,'host')
        self.assertEqual(len(result['cases']),23)
        rows={r['case']:r for r in result['cases']}
        self.assertEqual(sum(r['report_accepted'] for r in rows.values()),6)
        self.assertEqual(rows['rollback-error']['final_files'],'partial')
        self.assertFalse(rows['partial-write-error']['report_accepted'])
        self.assertEqual(rows['partial-write-error']['final_files'],'source')
        self.assertEqual(rows['roundtrip-restore']['final_files'],'source')
        self.assertEqual(rows['cleanup-error']['final_files'],'target')
        self.assertFalse(rows['cleanup-error']['report_accepted'])

    def test_tampered_file_trace_report_and_case_order_reject(self):
        variants=[]
        for key,value in (('ap_hex','00'),('write_trace',[]),('report_hex','00'),('native_status',-1),('inodes_preserved',False)):
            data=deepcopy(self.data);data['cases'][1][key]=value;variants.append(data)
        data=deepcopy(self.data);data['cases'].reverse();variants.append(data)
        for data in variants:
            with self.assertRaises(ValueError):program.validate(json.dumps(data).encode(),'host')

    def test_host_cannot_claim_linux(self):
        data={**self.data,'system':'Darwin'}
        with self.assertRaises(ValueError):program.validate(json.dumps(data).encode(),'docker')

    def test_ndebug_keeps_io_and_guards(self):
        files={**self.files,'driver.c':b'#define NDEBUG 1\n'+self.files['driver.c']}
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);lab.compile_lab(folder,files,'host')
            ran=subprocess.run([str(folder/'observer-lab')],capture_output=True,timeout=30,check=True)
            self.assertEqual(program.validate(ran.stdout,'host'),program.validate(self.raw,'host'))
            files['driver.c']=files['driver.c'].replace(b'int main(void) {',b'int main(void) { (void)sc(40,0,(i64)"/unexpected",0,0xc30,0,0);')
            lab.compile_lab(folder,files,'host')
            ran=subprocess.run([str(folder/'observer-lab')],capture_output=True,timeout=30)
            self.assertNotEqual(ran.returncode,0)
            self.assertIn(b'lab check failed',ran.stderr)

    def test_pinned_body_and_sha_code_are_unchanged_except_two_seams(self):
        _,original=program.worker.load_sources(ARCHIVE)
        source=original['src/fl23/native/installer.c']
        self.assertEqual(self.files['installer.c'].split(b'\nstatic i64 op(',1)[1].replace(b'void run_program(void)',b'void _init(void)'),source.split(b'\nstatic i64 op(',1)[1])
        self.assertEqual(self.files['sha256.h'],original['src/fl23/native/sha256.h'])
        self.assertEqual(self.files['LICENSE'],original['LICENSE'])

    def test_real_zig_static_arm64_compilation(self):
        if lab.customhost.compiler_command('zig') is None:self.skipTest('Pinned Zig required')
        with tempfile.TemporaryDirectory() as temp:
            binary=lab.compile_lab(Path(temp),self.files,'docker')
        self.assertEqual(binary['elf_machine'],183)
        self.assertTrue(binary['static_executable'])

class ProgramEntryTests(unittest.TestCase):
    def test_program_requires_archive_and_observer_rejects_it(self):
        for args in (['--suite','program'],['--archive','unused']):
            with self.assertRaises(SystemExit),patch.object(lab,'run') as run:
                lab.main(['--backend','host']+args)
            run.assert_not_called()

    def test_program_preflight_is_not_source_or_execution_validation(self):
        with patch.object(lab.shutil,'which',return_value='clang'),patch.object(program,'sources') as source,patch('builtins.print'):
            self.assertEqual(lab.main(['--suite','program','--backend','host','--check']),0)
        source.assert_not_called()

    def test_invalid_archive_stops_before_compilation(self):
        with tempfile.TemporaryDirectory() as temp:
            archive=Path(temp)/'bad.zip';archive.write_bytes(b'not a source archive')
            with patch.object(lab,'preflight',return_value={'status':'ready'}),patch.object(lab,'compile_lab') as compile:
                with self.assertRaises(ValueError):lab.run('host',suite='program',archive=archive)
            compile.assert_not_called()

    def test_blocked_docker_does_not_load_program_source(self):
        with patch.object(lab,'preflight',return_value={'status':'blocked','checks':[{'status':'blocked','reason':'docker_access_denied'}]}),patch.object(program,'sources') as source:
            with self.assertRaises(lab.Unavailable):lab.run('docker',suite='program',archive='unused')
        source.assert_not_called()

if __name__=='__main__':unittest.main()
