"""Self-made TIFF profiles, independent color expectations and conversion limits."""
import contextlib
import copy
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from lutphoto import dcpref as d, nativefit as n
from lutphoto._vendor.sonylooks.color import prophoto_to_srgb, srgb_encode
from lutphoto.cube import load_cube, evaluate


def tiff(values, endian='<', magic=0x4352):
    sizes = {2: 1, 3: 2, 4: 4, 10: 8, 11: 4}
    raw = bytearray((b'II' if endian == '<' else b'MM') + struct.pack(endian + 'HIH', magic, 8, len(values)))
    raw.extend(bytes(12 * len(values) + 4))
    for i, (tag, typ, data) in enumerate(values):
        at = 10 + i * 12
        raw[at:at+8] = struct.pack(endian + 'HHI', tag, typ, len(data) // sizes[typ])
        if len(data) <= 4:
            raw[at+8:at+12] = data.ljust(4, b'\0')
        else:
            raw[at+8:at+12] = struct.pack(endian + 'I', len(raw))
            raw.extend(data)
    return bytes(raw)


def profile(endian='<', magic=0x4352, dims=(4, 3, 2), encoding=0, tone=None):
    nh, ns, nv = dims
    table = np.zeros((nv, nh, ns, 3), dtype=endian + 'f4')
    table[..., 1:] = 1
    tone = [[0, 0], [1, 1]] if tone is None else tone
    return tiff([(50981, 4, struct.pack(endian + '3I', *dims)),
                 (50982, 11, table.tobytes()),
                 (50940, 11, np.asarray(tone, dtype=endian + 'f4').tobytes()),
                 (51108, 4, struct.pack(endian + 'I', encoding)),
                 (50721, 10, struct.pack(endian + '2i', 123, 1))], endian, magic)


class DcpTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'own.dcp').write_bytes(profile())
        self.model = {'schema': 'a7c2-look-calibration/1', 'coordinate_model': 'bt601-limited-provisional',
                      'response_matrix': np.eye(3).tolist(), 'inverse_axis': [0, 1], 'inverse_curve': [0, 1],
                      'inverse_matrix': np.eye(3).tolist(), 'evidence': 'Synthetic linear inverse for tests only',
                      'full_camera_characterization': False}
        self.spec = {'schema': d.SCHEMA, 'profile': 'own.dcp', 'calibration': 'own-model.json',
                     'attribution': 'Self-made tests; no donor profile', 'exposure_stops': 0,
                     'exposure_evidence': 'Synthetic no exposure adjustment', 'domain_policy': 'clip-and-report',
                     'cube_size': 17, 'seed': 42, 'training_samples': 512,
                     'conversion_thresholds': {'max_rgb_mae': .05, 'max_delta_e76_p95': 15},
                     'fit_thresholds': {'max_rgb_mae': .005, 'max_delta_e76_p95': 2}}
        self.spec_path = self.root / 'spec.json'
        self.save()

    def save(self):
        self.spec_path.write_bytes(n.json_bytes(self.spec))
        (self.root / 'own-model.json').write_bytes(n.json_bytes(self.model))

    def test_identity_look_uses_color_conversion_not_donor_matrix(self):
        rgb = np.random.default_rng(6).uniform(.01, .6, (31, 3))
        expected = np.clip(srgb_encode(rgb @ prophoto_to_srgb().T), 0, 1)
        for endian in ('<', '>'):
            for magic in (42, 0x4352):
                for dims in ((1, 3, 1), (4, 3, 2)):
                    for encoding in (0, 1):
                        p, tags = d.load_profile(profile(endian, magic, dims, encoding))
                        np.testing.assert_allclose(p.render(rgb), expected, atol=2e-14)
                        self.assertIn(50721, tags)
                        self.assertIn(50721, p.inventory()['ignored_calibration_tags'])

    def test_inverse_st_and_explicit_exposure_have_independent_expected_values(self):
        ref = d.load_spec(self.spec_path)[4]
        rgb = np.array([[.2, .4, .6], [.8, .6, .4]])
        np.testing.assert_allclose(ref(rgb), srgb_encode(rgb), atol=2e-14)
        self.spec['exposure_stops'] = -1; self.save()
        np.testing.assert_allclose(d.load_spec(self.spec_path)[4](rgb), srgb_encode(rgb / 2), atol=2e-14)

    def test_input_clipping_requires_explicit_policy_and_is_counted(self):
        self.spec['exposure_stops'] = 2; self.spec['domain_policy'] = 'reject'; self.save()
        with self.assertRaisesRegex(ValueError, 'outside'): d.load_spec(self.spec_path)[4]([[1, 1, 1]])
        self.spec['domain_policy'] = 'clip-and-report'; self.save()
        ref = d.load_spec(self.spec_path)[4]
        result = ref([[1, 1, 1], [0, 0, 0]])
        self.assertEqual((ref.input_clipped_rows, ref.rows_evaluated), (1, 2))
        np.testing.assert_allclose(result, [[1, 1, 1], [0, 0, 0]], atol=2e-14)
        for bad in ([[float('nan'), 0, 0]], [[-.1, 0, 0]], [0, 0, 0]):
            with self.assertRaises(ValueError): ref(bad)

    def test_partial_strength_is_explicit_st_blend_not_a_full_profile_claim(self):
        rgb = np.array([[.2, .4, .6], [.8, .6, .4]])
        self.spec['look_strength'] = .25; self.save()
        ref = d.load_spec(self.spec_path)[4]
        np.testing.assert_allclose(ref(rgb), .75 * rgb + .25 * srgb_encode(rgb), atol=2e-14)
        report = d.convert(self.spec_path, self.root / 'partial')
        self.assertEqual(report['look_strength'], .25)
        for value in (0, -1, 1.1, True):
            self.spec['look_strength'] = value; self.save()
            with self.assertRaises(ValueError): d.load_spec(self.spec_path)

    def test_container_rejects_truncation_chain_duplicate_and_payload_alias(self):
        raw = profile()
        def edit(offset, fmt, value):
            bad = bytearray(raw); struct.pack_into('<' + fmt, bad, offset, value); return bytes(bad)
        bads = [raw[:7], raw[:20], raw[:-1], edit(2, 'H', 43), edit(4, 'I', 0xffffffff),
                edit(8, 'H', 257), edit(10 + 5 * 12, 'I', 8), edit(22, 'H', 50981),
                edit(18, 'I', 10), edit(14, 'I', 0xffffffff), edit(12, 'H', 13)]
        for bad in bads:
            with self.subTest(raw=bad[:12]), self.assertRaises(ValueError): d.load_profile(bad)

    def test_render_semantics_reject_bad_table_and_curve(self):
        for raw in (profile(encoding=2), profile(tone=[[0, 0], [.5, .8], [1, .7]]),
                    profile(tone=[[0, 0], [.5, 1], [1, 1]]),
                    tiff([(51108, 4, struct.pack('<I', 0))]),
                    tiff([(50981, 4, struct.pack('<3I', 4, 3, 2))])):
            with self.assertRaises(ValueError): d.load_profile(raw)

    def test_limits_precede_renderer_and_excess_file_copy(self):
        with patch.object(d, 'MAX_DCP', 32), patch.object(d, '_renderer') as renderer:
            with self.assertRaises(ValueError): d.profile_bytes(self.root / 'own.dcp')
            with self.assertRaises(ValueError): d.load_profile(profile())
            renderer.assert_not_called()
        with patch.object(d, 'MAX_CURVE_POINTS', 1), self.assertRaises(ValueError): d.load_profile(profile())

    def test_spec_requires_explicit_model_exposure_domains_and_separate_thresholds(self):
        original = copy.deepcopy(self.spec)
        changes = [('schema', 'wrong'), ('exposure_stops', True), ('exposure_stops', 9),
                   ('cube_size', 66), ('cube_size', True), ('seed', -1), ('training_samples', 511),
                   ('domain_policy', 'implicit'), ('attribution', ''), ('exposure_evidence', ''),
                   ('conversion_thresholds', {}), ('fit_thresholds', {'max_rgb_mae': 0, 'max_delta_e76_p95': 2})]
        for key, value in changes:
            self.spec = {**original, key: value}; self.save()
            with self.subTest(key=key), self.assertRaises(ValueError): d.load_spec(self.spec_path)
        self.spec = original; del self.spec['exposure_stops']; self.save()
        with self.assertRaises(ValueError): d.load_spec(self.spec_path)

    def test_inverse_model_is_required_not_inferred_from_srgb_tag(self):
        original = copy.deepcopy(self.model)
        for update in ({'inverse_axis': []}, {'inverse_curve': [1, 0]}, {'inverse_matrix': np.zeros((3, 3)).tolist()},
                       {'full_camera_characterization': True}, {'evidence': ''}):
            self.model = {**original, **update}; self.save()
            with self.assertRaises(ValueError): d.load_spec(self.spec_path)

    def test_real_conversion_order_provenance_and_existing_fit_consumer(self):
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        out = self.root / 'converted'; report = d.convert(self.spec_path, out)
        self.assertTrue(report['project_exported'])
        cube = load_cube(out / 'reference.cube')
        nodes = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1], [.25, .5, .75]])
        np.testing.assert_allclose(evaluate(cube, nodes), srgb_encode(nodes), atol=5.1e-8)
        self.assertEqual(report['cube']['sha256'], n.digest((out / 'reference.cube').read_bytes()))
        self.assertEqual(report['model']['exported_sha256'], n.digest((out / 'model.json').read_bytes()))
        self.assertIn(50721, report['source']['unused_tag_ids'])
        for flag in ('actual_camera_accuracy_verified', 'device_integration_enabled', 'full_adobe_renderer', 'a7look_compatibility_verified'):
            self.assertIs(report[flag], False)
        ref, meta, *_ = n.load_project(out / 'project.json')
        self.assertEqual(meta['dcp_conversion_sha256'], n.digest((out / 'conversion.json').read_bytes()))
        np.testing.assert_allclose(ref(nodes), evaluate(cube, nodes))
        fitted = n.fit(out / 'project.json', self.root / 'candidate')
        self.assertFalse(fitted['actual_camera_accuracy_verified'])
        n.load_candidate(out / 'project.json', self.root / 'candidate/candidate.json')
        for name, raw in before.items(): self.assertEqual((self.root / name).read_bytes(), raw)

    def test_failed_conversion_retains_diagnostics_without_exporting_fit_project(self):
        self.spec['cube_size'] = 2
        self.spec['conversion_thresholds'] = {'max_rgb_mae': 1e-8, 'max_delta_e76_p95': 1e-8}; self.save()
        out = self.root / 'failed'; report = d.convert(self.spec_path, out)
        self.assertFalse(report['conversion_acceptance']['passed'])
        self.assertFalse((out / 'project.json').exists())
        self.assertTrue((out / 'reference.cube').is_file())

    def test_conversion_binding_rejects_report_cube_model_and_claim_changes(self):
        out = self.root / 'converted'; d.convert(self.spec_path, out)
        for name in ('reference.cube', 'model.json', 'conversion.json'):
            path = out / name; raw = path.read_bytes(); path.write_bytes(raw + b'\n')
            with self.subTest(name=name), self.assertRaises(ValueError): n.load_project(out / 'project.json')
            path.write_bytes(raw)
        report = json.loads((out / 'conversion.json').read_text())
        project = json.loads((out / 'project.json').read_text())
        for key, value in (('actual_camera_accuracy_verified', True), ('project_exported', False),
                           ('input_space', 'raw'), ('conversion_acceptance', []), ('cube', None)):
            raw = n.json_bytes({**report, key: value}); (out / 'conversion.json').write_bytes(raw)
            project['dcp_conversion']['sha256'] = n.digest(raw); (out / 'project.json').write_bytes(n.json_bytes(project))
            with self.assertRaises(ValueError): n.load_project(out / 'project.json')

    def test_existing_output_and_dependency_failure_do_not_overwrite(self):
        out = self.root / 'output'; out.mkdir(); (out / 'sentinel').write_bytes(b'keep')
        with patch.object(d, 'load_spec') as loader, self.assertRaises(ValueError): d.convert(self.spec_path, out)
        loader.assert_not_called(); self.assertEqual((out / 'sentinel').read_bytes(), b'keep')
        with patch.object(d, '_renderer', side_effect=ImportError), contextlib.redirect_stderr(io.StringIO()) as err:
            code = d.main(['--spec', str(self.spec_path), '--directory', str(self.root / 'missing')])
        self.assertEqual(code, 1); self.assertIn('requirements-dcp', err.getvalue())
        self.assertFalse((self.root / 'missing').exists())

    def test_cli_only_outputs_summary_and_never_imports_device_modules(self):
        result = subprocess.run([sys.executable, '-B', '-m', 'lutphoto.dcpref', '--spec', str(self.spec_path),
                                 '--directory', str(self.root / 'cli')], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(str(self.root), result.stdout)
        self.assertFalse(json.loads(result.stdout)['device_integration_enabled'])
        code = "import sys; import lutphoto.dcpref; assert not any(x.split('.')[0] in ('usb','macfl23','pmca','scipy') for x in sys.modules)"
        result = subprocess.run([sys.executable, '-B', '-c', code], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__': unittest.main()
