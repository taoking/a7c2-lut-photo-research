"""Private retained-worker builds; own frozen bundle fixtures, no USB."""
from dataclasses import replace
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from lutphoto import workerbuild as q
from research.tests import test_slotbundle as fixtures


class WorkerBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.SlotBundleTests.setUpClass()
        cls.addClassCleanup(fixtures.SlotBundleTests.doClassCleanups)

    def setUp(self):
        self.f = fixtures.SlotBundleTests(methodName='runTest')
        self.f.setUp(); self.addCleanup(self.f.doCleanups)
        self.output = self.f.root / 'workers'

    def compile(self, sources, kind, header, **kwargs):
        raw = b'OWN-COMPILED-FIXTURE-' + kind.encode() + bytes.fromhex(q.w.sha(header))
        return {'sha256': q.w.sha(raw), 'bytes': len(raw), 'compile_time_ABI_assertions_passed': True,
                'target_code_executed': False, 'manifest_header_sha256': q.w.sha(header)}, raw

    def bound(self):
        stack = self.f.f.bound()
        policy = self.f.f.b.policy
        stack.enter_context(patch.object(q.program, '_sources', return_value=(
            {'commit': policy.commit, 'archive_sha256': policy.archive_sha}, {})))
        stack.enter_context(patch.object(q.w, '_compile_payload', side_effect=self.compile))
        return stack

    def test_build_retains_exact_blobs_contracts_and_bundle_binding(self):
        self.f.create()
        with self.bound(): result, artifacts = q.build('own', self.f.directory, self.output)
        self.assertEqual(set(artifacts), {'program', 'names'})
        self.assertTrue(result['payloads_retained'])
        self.assertFalse(result['installation_authorized'])
        self.assertFalse(result['actual_execution_verified'])
        for kind, artifact in artifacts.items():
            self.assertEqual((self.output / ('source/' + kind + '.elf')).read_bytes(), artifact.blob)
            self.assertEqual((self.output / ('evidence/' + kind + '-contract.json')).read_bytes(), artifact.contract)
            self.assertEqual(json.loads(artifact.binding)['bundle_manifest_sha256'], result['bundle_manifest_sha256'])
            self.assertEqual(artifact.check(), json.loads(artifact.contract))
            with self.assertRaises(ValueError): replace(artifact, blob=artifact.blob + b'changed').check()
        self.assertEqual(json.loads((self.output / 'build.private.json').read_bytes()), result)
        for p in self.output.rglob('*'):
            if p.is_file(): self.assertEqual(p.stat().st_mode & 0o777, 0o600)

    def test_build_cannot_modify_existing_bundle_or_overwrite_prior_output(self):
        self.f.create()
        with self.bound():
            alias = self.f.directory / '..' / self.f.directory.name
            with self.assertRaises(ValueError):
                q.build('own', alias, self.f.directory / 'extra')
            for output in (self.f.directory, self.f.directory / 'extra', self.f.root):
                with self.assertRaises(ValueError): q.build('own', self.f.directory, output)
            q.build('own', self.f.directory, self.output)
            old = (self.output / 'build.private.json').read_bytes()
            with self.assertRaises(FileExistsError): q.build('own', self.f.directory, self.output)
        self.assertFalse((self.f.directory / 'extra').exists())
        self.assertEqual((self.output / 'build.private.json').read_bytes(), old)

    def test_reader_mutation_during_compile_rejects_completion_and_retains_partial_build(self):
        self.f.create()
        def changed(*args, **kwargs):
            path = self.f.directory / 'source/correction.table'
            path.write_bytes(path.read_bytes())
            return self.compile(*args, **kwargs)
        with self.bound(), patch.object(q.w, '_compile_payload', side_effect=changed):
            with self.assertRaises(ValueError): q.build('own', self.f.directory, self.output)
        self.assertFalse((self.output / 'build.private.json').exists())
        self.assertTrue((self.output / 'source/program.elf').exists())

    def test_no_program_change_keeps_names_worker_only(self):
        self.f.kwargs['ap_path'].write_bytes(self.f.f.own.target('stock', 1))
        self.f.kwargs['cp_path'].write_bytes(self.f.f.zero)
        self.f.create()
        with self.bound(): result, artifacts = q.build('own', self.f.directory, self.output)
        self.assertEqual(set(artifacts), {'names'})
        self.assertEqual(set(result['workers']), {'names'})

    def test_compiler_failure_preserves_evidence_without_completed_build(self):
        self.f.create()
        with self.bound(), patch.object(q.w, '_compile_payload', side_effect=ImportError('own missing compiler')):
            with self.assertRaises(ImportError): q.build('own', self.f.directory, self.output)
        self.assertFalse((self.output / 'build.private.json').exists())
        self.assertEqual(len(list((self.output / 'events').glob('*'))), 1)

    def test_artifact_hash_error_is_rejected_before_any_blob_publication(self):
        self.f.create()
        with self.bound(), patch.object(q.w, '_compile_payload', return_value=(
            {'sha256': 'aa' * 32, 'bytes': 3, 'compile_time_ABI_assertions_passed': True, 'target_code_executed': False}, b'BAD')):
            with self.assertRaises(ValueError): q.build('own', self.f.directory, self.output)
        self.assertFalse(list((self.output / 'source').glob('*')))


if __name__ == '__main__': unittest.main()
