"""End-to-end first-photo workflow with a synthetic look and twelve JPEGs."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from research import first_photo as first


class FirstPhotoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cube = self.root / 'reference.cube'
        self.cube.write_text('LUT_3D_SIZE 2\n' + '1 1 1\n' * 8)
        self.enterContext(patch.object(first, 'CUBE_SHA256', first.file_digest(self.cube)))
        self.plan = self.root / 'plan.json'
        self.shots = self.root / 'shots.json'
        self.output = self.root / 'result'
        self.pending, self.photos = first.templates()
        self.pending.update(reviewer='fixture', visual_criteria='preserve grey')
        for i, (scene, labels) in enumerate(first.SCENES.items()):
            self.pending['scenes'][scene].update(lighting='static', settings='manual',
                regions={labels[0]: [0, 0, 8, 8], labels[1]: [8, 0, 16, 8]})
            row = self.photos['scenes'][scene]
            row.update(aligned_srgb_confirmed=True, stable_settings_and_scene=True)
            (self.root / scene).mkdir()
            for role, offset in zip(first.ROLES, [0, 20, 1, 21]):
                self.photo(scene, role, 60 + 40 * i + offset)
        self.plan.write_text(json.dumps(self.pending))
        self.photos['plan_sha256'] = first.validate_plan(self.plan)[1]

    def photo(self, scene, role, level, iso=100):
        exif = Image.Exif()
        exif[34855] = iso
        Image.new('RGB', (16, 8), (level,) * 3).save(self.root / self.photos['scenes'][scene][role],
                                                     quality=100, exif=exif)

    def run_review(self):
        self.shots.write_text(json.dumps(self.photos))
        return first.measure(self.plan, self.shots, self.cube, self.output)

    def test_references_rendered_and_review_remains_separate(self):
        result = self.run_review()
        self.assertEqual(result['direction_supported_scenes'], list(first.SCENES))
        self.assertTrue(result['two_scene_repeatability_threshold_met'])
        self.assertIsNone(result['slot_effect_accepted'])
        self.assertIsNone(result['visual_quality_accepted'])
        self.assertEqual(result, json.loads((self.output / 'review.private.json').read_bytes()))
        for name, scene in result['scenes'].items():
            self.assertEqual(scene['sources']['reference']['sha256'], first.file_digest(self.output / (name + '.png')))
            self.assertIn('exposure', scene['missing_exif'])
        with self.assertRaises(FileExistsError):
            self.run_review()

    def test_scene_and_exposure_drift_retained_but_do_not_count(self):
        self.photo('colors', 'slot_a', 120, iso=400)
        self.photos['scenes']['range']['stable_settings_and_scene'] = False
        report = self.run_review()
        self.assertEqual(report['scenes']['colors']['differing_exif'], ['iso'])
        self.assertEqual(report['repeatable_scenes'], ['portrait'])
        self.assertFalse(report['two_scene_repeatability_threshold_met'])
        self.assertEqual(len(report['scenes']['range']['regions']), 2)

    def test_different_direction_is_not_a_slot_failure(self):
        for role, level in (('slot_a', 40), ('slot_b', 41)):
            self.photo('portrait', role, level)
        result = self.run_review()
        self.assertIn('portrait', result['repeatable_scenes'])
        self.assertNotIn('portrait', result['direction_supported_scenes'])

    def test_changed_plan_cube_or_reused_photo_rejected_before_render(self):
        self.plan.write_bytes(self.plan.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, '摘要'):
            self.run_review()
        self.photos['plan_sha256'] = first.file_digest(self.plan)
        raw = self.cube.read_bytes()
        self.cube.write_bytes(raw + b'\n')
        with self.assertRaisesRegex(ValueError, 'CUBE'):
            self.run_review()
        self.cube.write_bytes(raw)
        self.photo('portrait', 'st_a', 100)
        with self.assertRaisesRegex(ValueError, '重复'):
            self.run_review()
        self.assertFalse(self.output.exists())

    def test_new_templates_need_preselection(self):
        folder = self.root / 'new'
        self.assertEqual(first.main(['init', str(folder)]), 0)
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(first.main(['freeze', str(folder / 'plan.private.json')]), 1)
            self.assertEqual(first.main(['freeze', str(self.plan)]), 0)
        self.assertEqual(out.getvalue().strip(), self.photos['plan_sha256'])

    def test_original_changed_during_render(self):
        render = first.apply_photo
        def change(*args, **kwargs):
            result = render(*args, **kwargs)
            self.photo('portrait', 'st_a', 34)
            return result
        with patch.object(first, 'apply_photo', change), self.assertRaisesRegex(ValueError, '变化'):
            self.run_review()
        self.assertFalse((self.output / 'review.private.json').exists())
