"""Frozen-pair classification of own observations, without device simulation."""
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from lutphoto import settingsplan as q
from research.tests import test_settingsplan as fixtures


class SettingsClassificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.SettingsPlanTests.setUpClass()
        cls.addClassCleanup(fixtures.SettingsPlanTests.doClassCleanups)

    def setUp(self):
        self.f = fixtures.SettingsPlanTests(methodName='runTest')
        self.f.setUp(); self.addCleanup(self.f.doCleanups)
        self.f.create()
        self.f.write(self.f.ram); self.f.write(self.f.saved)

    def classify(self, **kwargs):
        values = dict(ram_path=self.f.ram, saved_path=self.f.saved,
                      ram_roles={'AP': 0, 'CP': 1}, saved_roles={'AP': 0, 'CP': 1})
        values.update(kwargs)
        with self.f.bound(): return q.classify_files('own', self.f.directory, **values)

    def test_source_target_and_unsaved_target_have_distinct_classifications(self):
        self.assertEqual(self.classify()['classification'], 'SOURCE_VALUES')
        self.f.write(self.f.ram, self.f.target_ap())
        result = self.classify()
        self.assertEqual(result['classification'], 'KNOWN_MIXTURE')
        self.assertEqual(result['observations']['ram']['selected_value_counts'],
                         {'source': 0, 'target': 9, 'unchanged': 0})
        self.assertEqual(result['observations']['saved']['selected_value_counts']['source'], 9)
        self.f.write(self.f.saved, self.f.target_ap())
        self.assertEqual(self.classify()['classification'], 'TARGET_VALUES')
        with self.assertRaises(ValueError): self.f.check('source')

    def test_known_partial_units_are_preserved_but_never_authorize_recovery(self):
        ap = dict(self.f.v.ap); key = 0x02cf0101
        ap[key] = self.f.target_ap()[key]; self.f.write(self.f.ram, ap)
        result = self.classify()
        self.assertEqual(result['classification'], 'KNOWN_MIXTURE')
        self.assertEqual(result['observations']['ram']['selected_value_counts']['target'], 1)
        for key in ('resume_allowed', 'recovery_authorized', 'settings_write_plan_enabled',
                    'actual_program_and_name_stage_verified', 'actual_observation_origin_verified',
                    'same_session_or_stability_verified', 'restore_verified', 'device_operations_enabled'):
            self.assertIs(result[key], False)
        self.assertTrue(result['programs_resources_and_live_evidence_required'])
        with self.assertRaises(ValueError): self.f.check('source')
        with self.assertRaises(ValueError): self.f.check('target')

    def test_unchanged_pair_and_neutral_fields_are_not_mislabeled_as_target(self):
        # A real second fixture bundle starts with ST values already selected.
        self.f.directory = self.f.root / 'unchanged'
        for path in (self.f.v.ram_path, self.f.v.saved_path, self.f.ram, self.f.saved):
            self.f.write(path, self.f.target_ap())
        self.f.create()
        result = self.classify()
        self.assertEqual(result['classification'], 'SOURCE_AND_TARGET_IDENTICAL')
        self.assertEqual(result['observations']['ram']['selected_value_counts'],
                         {'source': 0, 'target': 0, 'unchanged': 9})

    def test_unknown_missing_or_metadata_changed_selected_values_are_rejected(self):
        key = 0x02cf0201
        for value in (None, replace(self.f.v.ap[key], data=b'\xff' * 4),
                      replace(self.f.v.ap[key], attr=4, reset_data=b'RRRR'),
                      replace(self.f.v.ap[key], max_size=8)):
            for path in (self.f.ram, self.f.saved):
                ap = dict(self.f.v.ap)
                if value is None: del ap[key]
                else: ap[key] = value
                self.f.write(path, ap)
                with self.assertRaises(ValueError): self.classify()
                self.f.write(path)

    def test_unselected_changes_and_cp_changes_cannot_hide_in_partial_state(self):
        for key in (0x02cf0102, 0x02cf0300, 0x02cf0400):
            ap = dict(self.f.v.ap); ap[key] = replace(ap[key], data=b'Z' * len(ap[key].data))
            self.f.write(self.f.ram, ap)
            with self.assertRaises(ValueError): self.classify()
        self.f.write(self.f.ram)
        for key in self.f.v.cp:
            cp = dict(self.f.v.cp); cp[key] = replace(cp[key], data=b'CP-BAD')
            self.f.write(self.f.saved, cp=cp)
            with self.assertRaises(ValueError): self.classify()

    def test_existing_telemetry_and_outside_scope_boundaries_do_not_expand(self):
        ap = dict(self.f.v.ap)
        ap[0x02cf0b6e] = replace(ap[0x02cf0b6e], data=b'\x99\0\0\0')
        ap[0x02770015] = replace(ap[0x02770015], data=b'Y')
        self.f.write(self.f.ram, ap)
        r = self.classify()
        self.assertEqual(r['classification'], 'SOURCE_VALUES')
        self.assertEqual(r['observations']['ram']['outside_scope_changed_properties'], 1)
        self.assertFalse(r['other_runtime_groups_preservation_verified'])
        ap[0x02cf0b6e] = replace(ap[0x02cf0b6e], reset_data=b'RRRR')
        self.f.write(self.f.ram, ap)
        with self.assertRaises(ValueError): self.classify()

    def test_cli_private_output_explicit_roles_and_no_resume_or_stage_override(self):
        args = ['classify', *self.f.args()[1:], '--ram', str(self.f.ram), '--saved', str(self.f.saved),
                '--ram-roles', '0', '1', '--saved-roles', '0', '1']
        before = [p.read_bytes() for p in (self.f.ram, self.f.saved)]
        code, out, err = self.f.cli(args)
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(json.loads(out)['classification'], 'SOURCE_VALUES')
        self.assertNotIn('write_count', json.loads(out))
        self.assertIs(json.loads(out)['resume_allowed'], False)
        for secret in (str(self.f.root), '02cf', 'sha256', 'CP-OWN'): self.assertNotIn(secret, out)
        self.assertEqual(before, [p.read_bytes() for p in (self.f.ram, self.f.saved)])
        self.assertEqual((self.f.root / 'settings.private.json').stat().st_mode & 0o777, 0o600)
        for extra in (['--resume'], ['--stage', 'source'], ['--enable-device']):
            self.assertEqual(self.f.cli(args + extra)[0], 2)
        with self.assertRaises(ValueError): self.classify(saved_roles={'AP': 1, 'CP': 0})

    def test_bad_bundle_and_reader_close_failure_prevent_classification(self):
        close = q.b.i._Reader.close
        def fail(reader): close(reader); raise OSError('Own close uncertainty')
        with patch.object(q.b.i._Reader, 'close', fail), self.assertRaises(OSError): self.classify()
        self.f.f.rehash('evidence/settings-scoped.private.json', b'{}\n')
        with self.assertRaises(ValueError): self.classify()


if __name__ == '__main__': unittest.main()
