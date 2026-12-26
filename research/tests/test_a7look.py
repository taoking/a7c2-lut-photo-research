"""Self-authored envelopes: a valid grid must not hide unsupported stages."""
import base64
import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lutphoto import a7look
from lutphoto.__main__ import main


def document():
    # Exercise both signed boundaries, independent of the native encoder.
    return {'schema': 'a7c2-creative-look/1', 'name': 'Synthetic only',
            'target': {'model': 'ILCE-7CM2', 'firmware': '2.01'}, 'base': 'ST',
            'table_format': 'native-5x9x9-s7-planar',
            'table_base64': base64.b64encode(bytes([192, 0, 63]) * 405).decode(),
            'method': 'self-made test', 'attribution': 'No upstream look data'}


def encoded(doc):
    return json.dumps(doc).encode()


class A7LookTests(unittest.TestCase):
    def test_plain_table_and_input_binding(self):
        raw = encoded(document())
        result = a7look.inspect_bytes(raw)
        self.assertTrue(result['table_only_representation'])
        self.assertEqual(result['input_sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result['table_bytes'], 1215)
        self.assertEqual(result['table_sha256'], hashlib.sha256(bytes([192, 0, 63]) * 405).hexdigest())
        for key in ('full_document_validated', 'local_import_available', 'camera_compatibility_verified', 'camera_io'):
            self.assertIs(result[key], False)

    def test_legacy_multistage_cannot_pass_table_gate(self):
        doc = document()
        doc['native_photo'] = {'schema': 'a7c2-native-photo-relative/1'}
        result = a7look.inspect_bytes(encoded(doc))
        self.assertEqual(result['blocking_reasons'], ['native_photo_backend_not_integrated'])
        self.assertFalse(result['table_only_representation'])
        self.assertFalse(result['components'][0]['contents_validated'])

    def test_full_native_and_icon_remain_blocked_even_with_valid_grid(self):
        doc = document(); doc['schema'] = 'a7c2-creative-look/2'
        doc['edit_native'] = {'schema': 'a7c2-edit-native-fit/1', 'fitted': {'private': [1, 2, 3]}}
        doc['menu_icon'] = {'schema': 'a7c2-menu-icon/1', 'png_base64': 'opaque-not-validated'}
        result = a7look.inspect_bytes(encoded(doc))
        self.assertEqual(result['blocking_reasons'], ['edit_native_backend_not_integrated', 'menu_icon_backend_not_integrated'])
        self.assertEqual(result['checked_scope'], 'envelope-and-signed-table-only')
        self.assertFalse(result['full_document_validated'])
        self.assertNotIn('opaque-not-validated', json.dumps(result))
        self.assertNotIn('private', json.dumps(result))

    def test_schema_crossovers_and_missing_stages_rejected(self):
        full = {'schema': 'a7c2-edit-native-fit/1'}
        legacy = {'schema': 'a7c2-native-photo-relative/1'}
        for schema, extra in [('a7c2-creative-look/1', {'edit_native': full}),
                              ('a7c2-creative-look/2', {}),
                              ('a7c2-creative-look/2', {'edit_native': None}),
                              ('a7c2-creative-look/2', {'edit_native': full, 'native_photo': legacy})]:
            doc = document(); doc.update(schema=schema); doc.update(extra)
            with self.subTest(schema=schema, fields=list(extra)), self.assertRaises(ValueError):
                a7look.inspect_bytes(encoded(doc))

    def test_unknown_components_are_not_silently_accepted(self):
        for field in ('native_photo', 'menu_icon', 'raw_profile'):
            for value in ({}, [], '', {'schema': 'future/99'}):
                doc = document(); doc[field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    a7look.inspect_bytes(encoded(doc))

    def test_unknown_top_level_field_blocks_reduction(self):
        doc = document(); doc['future_color_stage'] = {'coefficients': [1]}
        result = a7look.inspect_bytes(encoded(doc))
        self.assertFalse(result['table_only_representation'])
        self.assertEqual(result['unreviewed_fields'], ['future_color_stage'])

    def test_embedded_reference_and_claims_are_not_exported_or_trusted(self):
        doc = document()
        doc['validation'] = {'camera_photos_and_preview_verified': True}
        doc['raw_profile'] = {'schema': 'a7c2-source-DCP-version/1', 'dcp_base64': 'PRIVATE_DCP'}
        doc['source_reference'] = {'path': '/private/synthetic', 'data_base64': 'PRIVATE_SOURCE'}
        result = a7look.inspect_bytes(encoded(doc))
        self.assertTrue(result['table_only_representation'])
        self.assertFalse(result['source_validation_claims_trusted'])
        self.assertFalse(result['camera_compatibility_verified'])
        self.assertEqual([p['field'] for p in result['components']], ['raw_profile', 'source_reference'])
        for value in ('PRIVATE_DCP', 'PRIVATE_SOURCE', '/private/synthetic', doc['table_base64']):
            self.assertNotIn(value, json.dumps(result))

    def test_wrong_target_base_format_and_version_rejected(self):
        for key, value in [('target', {'model': 'ILCE-7CR', 'firmware': '2.01'}),
                           ('target', {'model': 'ILCE-7CM2', 'firmware': '3.10'}),
                           ('base', 'S-Log3'), ('schema', 'a7c2-creative-look/3'),
                           ('table_format', 'future-format')]:
            doc = document(); doc[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                a7look.inspect_bytes(encoded(doc))

    def test_invalid_table_lengths_encoding_and_signed_ranges(self):
        bad = [b'', bytes(1214), bytes(1216)]
        bad += [bytes([v]) + bytes(1214) for v in (64, 127, 128, 191)]
        for raw in bad:
            doc = document(); doc['table_base64'] = base64.b64encode(raw).decode()
            with self.subTest(length=len(raw)), self.assertRaises(ValueError):
                a7look.inspect_bytes(encoded(doc))
        for value in (None, [], '!' * 1620, 'é' * 1620):
            doc = document(); doc['table_base64'] = value
            with self.assertRaises(ValueError): a7look.inspect_bytes(encoded(doc))

    def test_invalid_names_use_utf8_byte_limit(self):
        for name in ('', 'x' * 64, '中' * 22, '\ud800', 'a\n', '\x7f', 3):
            doc = document(); doc['name'] = name
            with self.assertRaises(ValueError): a7look.inspect_bytes(encoded(doc))
        doc = document(); doc['name'] = '中' * 21
        self.assertEqual(a7look.inspect_bytes(encoded(doc))['name'], doc['name'])

    def test_bom_duplicate_nonfinite_and_malformed_json(self):
        raw = encoded(document())
        self.assertTrue(a7look.inspect_bytes(b'\xef\xbb\xbf' + raw)['table_only_representation'])
        bad = [b'[]', b'null', b'\xff', b'{', b'[' * 2000 + b']' * 2000,
               raw[:-1] + b', "base": "ST"}',
               raw[:-1] + b', "validation": {"x": 1, "x": 2}}']
        bad += [raw[:-1] + b', "validation": {"metric": ' + v + b'}}'
                for v in (b'NaN', b'Infinity', b'-Infinity', b'1e999')]
        for value in bad:
            with self.assertRaises(ValueError): a7look.inspect_bytes(value)

    def test_bounded_read_and_no_input_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'source.a7look'; raw = encoded(document()); path.write_bytes(raw)
            self.assertTrue(a7look.inspect_file(path)['table_only_representation'])
            self.assertEqual(path.read_bytes(), raw)
            self.assertEqual(list(Path(tmp).iterdir()), [path])
            with patch.object(a7look, 'MAX_BYTES', len(raw) - 1), self.assertRaises(ValueError):
                a7look.inspect_file(path)

    def test_cli_returns_distinct_inspection_policy_and_invalid_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'look.a7look'; doc = document()
            for body, flag, expected in [(doc, [], 0), (doc, ['--require-table-only'], 0),
                    ({**doc, 'menu_icon': {'schema': 'a7c2-menu-icon/1'}}, [], 0),
                    ({**doc, 'menu_icon': {'schema': 'a7c2-menu-icon/1'}}, ['--require-table-only'], 2),
                    ({**doc, 'base': 'BW'}, [], 1)]:
                raw = encoded(body); path.write_bytes(raw)
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(main(['inspect-a7look', str(path), *flag]), expected)
                self.assertEqual(path.read_bytes(), raw)
                if expected != 1: self.assertFalse(json.loads(out.getvalue())['camera_io'])
                else: self.assertIn('STOPPED:', err.getvalue())

    def test_inspector_does_not_import_usb_device_or_fitting_stack(self):
        code = '''import sys
from lutphoto import a7look
assert not any(m == 'usb' or m.startswith(('usb.', 'macfl23', 'lutphoto.capture', 'numpy', 'scipy')) for m in sys.modules)
'''
        completed = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == '__main__':
    unittest.main()
