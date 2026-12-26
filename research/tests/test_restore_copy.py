"""A real file copy of a paired synthetic 74-file capture and 150-payload bundle."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from research import verify_restore_copy as check
from research.tests import test_slotbundle, test_capturefull
from research.tests.test_captureidentity import snapshot_with_serial


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class RestoreCopyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_slotbundle.SlotBundleTests.setUpClass()
        cls.addClassCleanup(test_slotbundle.SlotBundleTests.doClassCleanups)
        bundle = test_slotbundle.SlotBundleTests('runTest')
        bundle.setUp()
        cls.addClassCleanup(bundle.doCleanups)
        capture = test_capturefull.FullTests('runTest')
        capture.setUp()
        cls.addClassCleanup(capture.doCleanups)
        cls.bundle = bundle
        materials = bundle.kwargs
        selection = bundle.f.f
        selection.selection['slots']['1']['name'] = 'Astia25%'
        selection.save_selection()
        for role in ('ram_path', 'saved_path'):
            path = materials[role]
            path.write_bytes(snapshot_with_serial(path.read_bytes()))
        bundle.create()
        capture.p.f.policy = bundle.f.b.policy
        files = dict(capture.files)
        for name, role in [('appFw.so', 'ap_path'), ('cpapp-b.bin', 'cp_path'),
                           ('ram', 'ram_path'), ('saved', 'saved_path')]:
            files[name] = materials[role].read_bytes()
        for path in selection.resources.iterdir():
            files['resources/' + path.name] = path.read_bytes()
        value, args = capture.call(capture.world(files=files))
        if value['phase'] != 'CAPTURE_COMPLETE':
            raise AssertionError(value['errors'])
        cls.original = args
        cls.anchors = dict(receipt_sha256=sha(args['receipt']), manifest_sha256=sha(bundle.directory / check.slotbundle.MANIFEST),
                           review_sha256=json.loads((bundle.directory / 'evidence/review.private.json').read_bytes())['target_review_sha256'])

    def setUp(self):
        from tempfile import TemporaryDirectory
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.args = dict(archive='own', capture=root/'capture', receipt=root/'receipt.json',
                         bundle=root/'bundle', **self.anchors)
        shutil.copytree(self.original['directory'], self.args['capture'])
        shutil.copy2(self.original['receipt'], self.args['receipt'])
        shutil.copytree(self.bundle.directory, self.args['bundle'])
        self.enterContext(self.bundle.f.bound())

    def test_unmodified_copy_and_independent_pins(self):
        self.assertEqual(check.verify(**self.args), {
            'classification': 'RECOVERY_COPY_CONTENTS_CHECKED', 'capture_materials': 74, 'bundle_payloads': 150,
            'snapshot_observations': 4, 'independent_medium_verified': False, 'camera_restore_verified': False})
        for key in self.anchors:
            with self.subTest(key=key), self.assertRaises(ValueError):
                check.verify(**(self.args | {key: '0' * 64}))

    def test_missing_end_snapshot_and_read_interruption(self):
        name = 'evidence/settings-saved-end.bin'
        read = os.read
        target = (self.args['capture'] / name).stat()
        prefix = bytearray()
        def interrupt(fd, limit):
            if os.path.samestat(os.fstat(fd), target):
                if not prefix:
                    prefix.extend(read(fd, min(9, limit)))
                    return bytes(prefix)
                raise OSError('private diagnostic')
            return read(fd, limit)
        argv = [arg for k, v in self.args.items() for arg in ('--' + k.replace('_', '-'), str(v))]
        error = io.StringIO()
        with patch.object(os, 'read', interrupt), redirect_stderr(error):
            self.assertEqual(check.main(argv), 1)
        self.assertEqual(len(prefix), 9)
        self.assertEqual(json.loads(error.getvalue()), {'classification': 'COPY_NOT_VERIFIED', 'reason': 'OSError'})
        (self.args['capture']/name).unlink()
        with self.assertRaisesRegex(check.CopyMismatch, 'settings-saved-end'):
            check.verify(**self.args)

    def test_cli_anchors_from_original_files_and_refuses_self_comparison(self):
        args = {k: self.args[k] for k in ('archive', 'capture', 'receipt', 'bundle')}
        args.update(original_receipt=self.original['receipt'], original_bundle=self.bundle.directory)
        argv = [arg for k, v in args.items() for arg in ('--' + k.replace('_', '-'), str(v))]
        result = io.StringIO()
        with redirect_stdout(result):
            self.assertEqual(check.main(argv), 0)
        self.assertEqual(json.loads(result.getvalue())['classification'], 'RECOVERY_COPY_CONTENTS_CHECKED')
        for key in ('receipt', 'bundle'):
            with self.assertRaisesRegex(check.CopyMismatch, 'Separate original'):
                check.verify_from_originals(**(args | {'original_' + key: args[key]}))

    def test_media_is_checked_before_and_after_content_readback(self):
        args = {k: self.args[k] for k in ('archive', 'capture', 'receipt', 'bundle')}
        args.update(original_receipt=self.original['receipt'], original_bundle=self.bundle.directory,
                    original_capture=self.original['directory'])
        argv = ['--check-media'] + [arg for k, v in args.items() for arg in ('--' + k.replace('_', '-'), str(v))]
        for after in ('unchanged', 'changed'):
            output, errors = io.StringIO(), io.StringIO()
            with patch.object(check.restore_media, 'sample', side_effect=['unchanged', after]) as sample, \
                    redirect_stdout(output), redirect_stderr(errors):
                code = check.main(argv)
            self.assertEqual(sample.call_count, 2)
            if after == 'unchanged':
                self.assertEqual(code, 0)
                self.assertIs(json.loads(output.getvalue())['distinct_backing_disks_reported_by_macos'], True)
                self.assertIs(json.loads(output.getvalue())['independent_medium_verified'], False)
            else:
                self.assertEqual(code, 1)
                self.assertFalse(output.getvalue())
                self.assertIn('topology changed', errors.getvalue())

    def test_swapped_bundle_with_its_own_valid_manifest(self):
        selection = self.bundle.f.f
        original = selection.selection_path.read_bytes()
        self.addCleanup(selection.selection_path.write_bytes, original)
        selection.selection_path.write_bytes(original + b' ')
        other = self.args['bundle'].with_name('other')
        self.bundle.create(other)
        self.assertEqual(self.bundle.inspect(other)['phase'], 'CONSISTENT_OFFLINE_BUNDLE')
        with self.assertRaisesRegex(check.CopyMismatch, 'accepted manifest'):
            check.verify(**(self.args | {'bundle': other}))

    def test_valid_bundle_from_different_snapshot_fails_with_its_own_pins(self):
        ram = self.bundle.kwargs['ram_path']
        original = ram.read_bytes()
        self.addCleanup(ram.write_bytes, original)
        ram.write_bytes(snapshot_with_serial(original, serial=b'abcd'))
        other = self.args['bundle'].with_name('different-body')
        self.bundle.create(other)
        alternate = dict(bundle=other, manifest_sha256=sha(other / check.slotbundle.MANIFEST),
                         review_sha256=json.loads((other / 'evidence/review.private.json').read_bytes())['target_review_sha256'])
        with self.assertRaisesRegex(check.CopyMismatch, 'Bundle snapshot differs'):
            check.verify(**(self.args | alternate))

    def archive_sources(self):
        from research import recovery_archive as recovery
        root = self.args['capture'].parent
        archive = root / 'own.zip'
        archive.write_bytes(b'synthetic upstream')
        def record(name, value):
            path = root / recovery.RECORDS[name]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(value))
            return sha(path)
        material = record('material', {'fixture': True})
        record('acceptance', dict(node='J4', node_accepted=True, prior_material_review_sha256=material))
        base = dict(selected_slot=1, display_name='Astia25%', look_strength=0.25)
        source = self.args['bundle'] / 'source'
        selection = record('selection', dict(base, look='Astia', owner_confirmed=True,
                           selection_sha256=sha(source/'selection.json'), candidate_sha256=sha(source/'candidate.json'),
                           table_sha256=sha(source/'correction.table')))
        record('closeout', dict(state='ENDED_OWNER_BUNDLE_REVIEWED', owner_closeout_confirmed=True,
               evidence_sha256={'selection-confirmed.private.json': selection}, result=base))
        return dict(archive=archive, records=root, **{k: self.args[k] for k in ('capture', 'receipt', 'bundle')})

    @unittest.skipUnless(Path('/usr/bin/aa').exists(), 'macOS Apple Archive')
    def test_encrypted_roundtrip_local_only_and_failures(self):
        from research import recovery_archive as recovery
        import subprocess
        args = self.archive_sources()
        root = args['records']
        password = os.urandom(24).hex().encode()
        output = root / 'recovery.aea'
        before = set(root.iterdir())
        result = recovery.create(output, password, **args)
        self.assertEqual(set(root.iterdir()) - before, {output})
        self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        self.assertEqual(result['archive_sha256'], sha(output))
        self.assertFalse(result['distinct_backing_disks_reported_by_macos'])
        self.assertFalse(result['camera_restore_verified'])
        self.assertEqual(result['capture_materials'], 74)
        self.assertEqual(result['bundle_payloads'], 150)
        with self.assertRaises(FileExistsError):
            recovery.create(output, password, **args)
        copy = root / 'copy.aea'
        shutil.copyfile(output, copy)
        with patch.object(recovery.restore_media, 'sample', return_value='separate') as sample:
            report = recovery.verify(copy, password, sha(output), root, original=output)
            self.assertTrue(report['distinct_backing_disks_reported_by_macos'])
            self.assertFalse(report['independent_medium_verified'])
            self.assertEqual(sample.call_count, 2)
        with patch.object(recovery.restore_media, 'sample', side_effect=['before', 'after']):
            with self.assertRaisesRegex(ValueError, 'topology'):
                recovery.verify(copy, password, sha(output), root, original=output)
        with self.assertRaises(subprocess.CalledProcessError):
            recovery.verify(copy, password + b'x', sha(output), root)
        copy.write_bytes(copy.read_bytes()[:-1])
        with patch.object(recovery, '_apple_archive') as decoder, self.assertRaises(ValueError):
            recovery.verify(copy, password, sha(output), root)
        decoder.assert_not_called()
        self.assertEqual(set(root.iterdir()) - before, {output, copy})

    def test_archive_requires_matching_j4_j5_and_frozen_table(self):
        from research import recovery_archive as recovery
        args = self.archive_sources()
        root = args['records']
        output = root / 'private.aea'
        for key in ('material', 'selection', 'closeout'):
            file = root / recovery.RECORDS[key]
            raw = file.read_bytes()
            file.write_bytes(raw + b' ' if key != 'closeout' else raw.replace(b'0.25', b'0.50'))
            with self.subTest(key=key), patch.object(recovery, '_apple_archive') as writer, self.assertRaises(ValueError):
                recovery.create(output, os.urandom(24).hex().encode(), **args)
            writer.assert_not_called()
            self.assertFalse(output.exists())
            file.write_bytes(raw)

    def test_archive_rejects_symlink_and_keeps_error_private(self):
        from research import recovery_archive as recovery
        root = self.args['capture'].parent
        bad = root / 'private-name'
        bad.symlink_to(self.args['receipt'])
        error = io.StringIO()
        with redirect_stderr(error), patch.object(recovery.getpass, 'getpass', return_value='example-only-password'):
            code = recovery.main(['verify', '--encrypted', str(bad), '--digest', sha(bad), '--workspace', str(root)])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(error.getvalue())['classification'], 'ARCHIVE_NOT_VERIFIED')
        self.assertNotIn(str(root), error.getvalue())
        self.assertNotIn('example-only', error.getvalue())
