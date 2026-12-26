"""Native names worker with synthetic files; never a camera or Docker call."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from research.arm_lab import names, __main__ as lab
from research.tests.test_program_lab import ARCHIVE

class NamesNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ARCHIVE.exists() or not shutil.which('clang'):raise unittest.SkipTest('Pinned archive and clang required')
        cls.files,cls.provenance=names.sources(ARCHIVE)
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp);lab.compile_lab(p,cls.files,'host')
            cls.raw=subprocess.run([str(p/'observer-lab')],check=True,capture_output=True,timeout=30).stdout
        cls.data=json.loads(cls.raw)

    def test_complete_cases_two_layouts_and_hardlink_roundtrip(self):
        result=names.validate(self.raw,'host');rows={r['name']:r for r in result['cases']}
        self.assertEqual(len(rows),22);self.assertEqual(sum(r['report_accepted'] for r in rows.values()),6)
        self.assertEqual(rows['install']['old_inode_links'],68)
        self.assertEqual(rows['roundtrip-restore']['restored_inodes'],68)
        self.assertEqual(rows['reconstruct-restore']['staged'],68)
        self.assertEqual(rows['rollback-error']['committed'],1)
        self.assertEqual(rows['restore-rename-error']['restored'],1)
        self.assertEqual([names.c.decode_resource(p[0])['count'] for p in names.fixtures()],[2860,2866])

    def test_each_report_and_all_68_resource_or_residue_hashes_are_checked(self):
        for key in ('actual','backup','stage'):
            data=deepcopy(self.data);data['cases'][1]['resources'][67][key]='00'*32
            with self.subTest(key=key),self.assertRaises(ValueError):names.validate(json.dumps(data).encode(),'host')
        for key,val in (('report_hex','00'),('renames',0),('status',0),('rollback',0),('phase',9),('ap_sha256','00'*32),('mount_readonly',False)):
            data=deepcopy(self.data);data['cases'][14][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):names.validate(json.dumps(data).encode(),'host')

    def test_missing_reordered_or_extra_case_rejects(self):
        for cases in (self.data['cases'][:-1],self.data['cases'][::-1],self.data['cases']*2):
            with self.assertRaises(ValueError):names.validate(json.dumps({**self.data,'cases':cases}).encode(),'host')

    def test_host_cannot_claim_linux(self):
        with self.assertRaises(ValueError):names.validate(json.dumps({**self.data,'system':'Darwin'}).encode(),'docker')

    def test_only_syscall_and_entry_seams_differ_from_verified_source(self):
        _,original=names.w.load_sources(ARCHIVE);raw=original['src/looks/native/names.c']
        self.assertEqual(self.files['names.c'].split(b'\nstatic i64 op(',1)[1].replace(b'void run_names(void)',b'void _init(void)'),raw.split(b'\nstatic i64 op(',1)[1])
        self.assertEqual(self.files['sha256.h'],original['src/fl23/native/sha256.h'])
        self.assertEqual(self.files['LICENSE'],original['LICENSE'])

    def test_ndebug_keeps_effects_and_rejects_unlisted_paths(self):
        files={**self.files,'driver.c':b'#define NDEBUG 1\n'+self.files['driver.c']}
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp);lab.compile_lab(p,files,'host')
            ran=subprocess.run([str(p/'observer-lab')],check=True,capture_output=True,timeout=30)
            self.assertEqual(names.validate(ran.stdout,'host'),names.validate(self.raw,'host'))
            files['driver.c']=files['driver.c'].replace(b'int main(void){',b'int main(void){ char rejected[256];local("/unexpected",rejected);')
            lab.compile_lab(p,files,'host');ran=subprocess.run([str(p/'observer-lab')],capture_output=True,timeout=30)
            self.assertNotEqual(ran.returncode,0);self.assertIn(b'lab check failed',ran.stderr)

    def test_actual_static_linux_compilation(self):
        if lab.customhost.compiler_command('zig') is None:self.skipTest('Pinned Zig required')
        with tempfile.TemporaryDirectory() as temp:binary=lab.compile_lab(Path(temp),self.files,'docker')
        self.assertEqual(binary['elf_machine'],183);self.assertTrue(binary['static_executable'])

class NamesEntryTests(unittest.TestCase):
    def test_archive_required_and_bad_archive_stops_before_compile(self):
        with self.assertRaises(SystemExit),patch.object(lab,'run') as run:lab.main(['--backend','host','--suite','names'])
        run.assert_not_called()
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'bad.zip';p.write_bytes(b'BAD')
            with patch.object(lab,'preflight',return_value={'status':'ready'}),patch.object(lab,'compile_lab') as compile:
                with self.assertRaises(ValueError):lab.run('host',suite='names',archive=p)
            compile.assert_not_called()

    def test_preflight_does_not_load_sources_and_block_is_not_execution(self):
        with patch.object(lab,'preflight',return_value={'status':'ready'}),patch.object(names,'sources') as source,patch('builtins.print'):
            self.assertEqual(lab.main(['--suite','names','--backend','host','--check']),0)
        source.assert_not_called()
        with patch.object(lab,'preflight',return_value={'status':'blocked','checks':[{'status':'blocked','reason':'docker_access_denied'}]}),patch.object(names,'sources') as source:
            with self.assertRaises(lab.Unavailable):lab.run('docker',suite='names',archive='unused')
        source.assert_not_called()

if __name__=='__main__':unittest.main()
