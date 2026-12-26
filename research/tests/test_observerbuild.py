"""Observer builder failure evidence on own bundles, no device access."""
from unittest.mock import patch
import unittest

from lutphoto import runtimeobserve as q
from research.tests import test_slotbundle as fixtures
from research.tests.test_runtimeobserve import artifact


class ObserverBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.SlotBundleTests.setUpClass(); cls.addClassCleanup(fixtures.SlotBundleTests.doClassCleanups)

    def setUp(self):
        self.f=fixtures.SlotBundleTests(methodName='runTest');self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.f.create();self.output=self.f.root/'observer'

    def bound(self):
        stack=self.f.f.bound()
        stack.enter_context(patch.object(q.r,'verify_sources',return_value={}))
        stack.enter_context(patch.object(q.r,'_metadata',return_value=(b'own-header',artifact().check())))
        return stack

    @staticmethod
    def compile(header,sources,native):
        raw=b'own-nonexecutable-observer-fixture'
        report={'sha256':q.w.sha(raw),'bytes':len(raw),'compile_time_ABI_assertions_passed':True,
                'target_code_executed':False,'observer_source_sha256':q.w.sha(native),
                'probe_source_sha256':q.w.sha(sources['src/fl23/native/probe.c']),
                'manifest_header_sha256':q.w.sha(header)}
        return report,raw

    def test_new_build_reopens_and_binds_nonce_sources_and_exclusive_output(self):
        with self.bound(),patch.object(q,'_compile',side_effect=self.compile):
            result,built=q.build('own',self.f.directory,self.output,{'src/fl23/native/probe.c':b'own'})
            self.assertEqual(built.check(),result['contract'])
            self.assertEqual((self.output/'source/observer.elf').read_bytes(),built.blob)
            with self.assertRaises(FileExistsError):q.build('own',self.f.directory,self.output,{'src/fl23/native/probe.c':b'own'})
        self.assertFalse(result['program_write_authorized'])

    def test_reader_changes_during_compile_leave_partial_without_completion(self):
        def mutate(*args):
            path=self.f.directory/'source/correction.table';path.write_bytes(path.read_bytes())
            return self.compile(*args)
        with self.bound(),patch.object(q,'_compile',side_effect=mutate):
            with self.assertRaises(ValueError):q.build('own',self.f.directory,self.output,{'src/fl23/native/probe.c':b'own'})
        self.assertTrue((self.output/'source/observer.elf').exists())
        self.assertFalse((self.output/'build.private.json').exists())

    def test_bad_source_alias_and_compile_failure_cannot_publish_complete_build(self):
        alias=self.f.directory/'..'/self.f.directory.name
        with self.assertRaises(ValueError):q.build('own',alias,self.f.directory/'bad',{})
        self.assertFalse((self.f.directory/'bad').exists())
        with self.bound(),patch.object(q,'_compile',side_effect=ValueError('own rejected compiler')):
            with self.assertRaises(ValueError):q.build('own',self.f.directory,self.output,{'src/fl23/native/probe.c':b'own'})
        self.assertFalse((self.output/'build.private.json').exists())
        self.assertEqual(len(list((self.output/'events').glob('*.json'))),1)

    def test_target_observer_is_derived_from_bundle_and_guard_changes_reject(self):
        with self.bound(),q.settingsplan.b._open_bundle('own',self.f.directory) as (_,inputs,review,_):
            offset=next(i for i,(a,b) in enumerate(zip(inputs.ap,review.programs['AP'])) if a==b)
            signatures={offset:inputs.ap[offset:offset+1].hex()}
            expected=q.w.sha(review.programs['AP'])
        sources={'src/fl23/native/probe.c':b'own',q.r.PYTHON_SOURCE:('SIGNATURES='+repr(signatures)).encode()}
        with self.bound(),patch.object(q,'_compile',side_effect=self.compile):
            result,built=q.build('own',self.f.directory,self.output,sources,program_state='target')
            self.assertEqual(built.check()['AP_sha256'],expected)
            self.assertEqual(result['contract']['program_state'],'target')
            signatures[offset]=bytes([int(signatures[offset],16)^1]).hex()
            sources[q.r.PYTHON_SOURCE]=('SIGNATURES='+repr(signatures)).encode()
            with self.assertRaisesRegex(ValueError,'guard'):
                q.build('own',self.f.directory,self.f.root/'bad-guard',sources,program_state='target')
        with self.assertRaises(ValueError): q.build('own',self.f.directory,self.f.root/'bad-phase',{},program_state='unknown')
        self.assertFalse((self.f.root/'bad-phase').exists())


if __name__=='__main__':unittest.main()
