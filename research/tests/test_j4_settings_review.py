"""Ordinary synthetic files for the J4 consumer recheck; no USB."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from research import review_j4_settings as m
from research.tests import test_settingsbinding as fixture_binding
from research.tests import test_array_reset as arrays
from research.tests.test_captureidentity import SERIAL


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture_binding.SettingsBindingTests(methodName='runTest'); self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root = self.f.root.resolve(); self.directory = self.root / 'job'
        self.directory.mkdir(mode=0o700); (self.directory / 'session.lock').touch(mode=0o600)
        self.ap = {**self.f.ap, **arrays.rows(4), arrays.ARRAY + 2: m.bk4.Property(0, bytes(64), None, 64),
                   m.captureidentity.SERIAL_PROPERTY: m.bk4.Property(0, SERIAL, None, 4)}
        self.raw = arrays.packed(self.ap)[0] + arrays.packed(self.f.cp)[0]
        self.value = {'schema': 'a7c2-service-capture-result/2', 'phase': 'CAPTURE_COMPLETE', 'files': {}, 'snapshots': {},
                      'observations': {'usb_model': 'ILCE-7CM2', 'service_identity': m.captureidentity.from_snapshot(self.raw, model='ILCE-7CM2')}}
        self.receipt = self.root / 'receipt.json'
        blobs = {m.captureinspect.CORE[0]: self.f.ap_path.read_bytes(), m.captureinspect.CORE[1]: self.f.cp_path.read_bytes()}
        blobs.update({name: self.raw for name in m.captureinspect.CORE[2:]})
        blobs.update({'resources/' + name: m.c.synthetic_resource(False) for name in m.c.RESOURCE_FILES})
        for name, raw in blobs.items(): self.put(name, raw)

    def put(self, name, raw):
        path = self.directory / name; path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(raw); path.chmod(0o600)
        self.value['files'][name] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
        if name in m.captureinspect.CORE[2:]: self.value['snapshots'][name] = m.capturescope.inspect(raw)
        self.receipt.write_text(json.dumps(self.value)); self.receipt.chmod(0o600)

    def check(self, classification='CONSISTENT_SERVICE_CAPTURE_RECORDS'):
        # Baseline event-graph tests live in test_capturefullinspect; this suite
        # isolates it and exercises real file readers and downstream consumers.
        with patch.object(m.capturefullinspect, 'inspect', return_value={'classification': classification, 'material_fingerprints_checked': 74}), \
             patch.object(m.p, '_load_policy', return_value=self.f.policy):
            return m.inspect('own fixture', self.directory, self.receipt)

    def test_strict_four_states_and_six_in_memory_inverse_cases_no_exports(self):
        before = {p: p.read_bytes() for p in self.directory.rglob('*') if p.is_file()}
        receipt = self.receipt.read_bytes(); result = self.check()
        self.assertTrue(result['validation_complete']); self.assertEqual(result['descriptor_rows'], 62)
        self.assertEqual(result['single_slot_scoped_inverse_cases'], 6)
        self.assertTrue(result['four_state_values_resets_layout_checked'])
        self.assertEqual(len(result['snapshot_checks']), 4)
        for key in ('device_operations', 'physical_chip_roles_independently_verified', 'node_accepted', 'targets_saved'):
            self.assertFalse(result[key])
        self.assertEqual(before, {p: p.read_bytes() for p in self.directory.rglob('*') if p.is_file()})
        self.assertEqual(receipt, self.receipt.read_bytes())
        text = json.dumps(result)
        for forbidden in ('serial_sha256', 'service_identity', 'data_hex', str(self.root)):
            self.assertNotIn(forbidden, text)

    def test_incomplete_capture_refused_before_second_reader(self):
        with patch.object(m.captureinspect, '_Reader', side_effect=AssertionError('opened')):
            with self.assertRaises(ValueError): self.check('NEEDS_REVIEW')

    def test_changed_file_is_rejected(self):
        (self.directory / m.captureinspect.CORE[2]).write_bytes(self.raw[:-1] + b'!')
        with self.assertRaises(ValueError): self.check()

    def test_true_array_default_change_stops_even_with_updated_legacy_scope(self):
        ap = dict(self.ap); ap[arrays.ARRAY] = replace(ap[arrays.ARRAY], reset_data=b'FAIL')
        self.put(m.captureinspect.CORE[4], arrays.packed(ap)[0] + arrays.packed(self.f.cp)[0])
        with self.assertRaisesRegex(ValueError, 'reset'): self.check()

    def test_reversed_images_rejected(self):
        self.put(m.captureinspect.CORE[2], arrays.packed(self.f.cp)[0] + arrays.packed(self.ap)[0])
        with self.assertRaises(ValueError): self.check()

    def test_wrong_identity_or_legacy_summary_rejected(self):
        self.value['observations']['service_identity']['serial_sha256'] = '0' * 64
        self.receipt.write_text(json.dumps(self.value))
        with self.assertRaisesRegex(ValueError, 'identity'): self.check()
        self.value['observations']['service_identity'] = m.captureidentity.from_snapshot(self.raw, model='ILCE-7CM2')
        self.value['snapshots'][m.captureinspect.CORE[2]]['positional_sha256'][0] = '0' * 64
        self.receipt.write_text(json.dumps(self.value))
        with self.assertRaisesRegex(ValueError, 'Historical'): self.check()


if __name__ == '__main__': unittest.main()
