import json
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image
from research.photo_patch_review import review


class PhotoReviewTests(unittest.TestCase):
    def test_portrait_jpegs_share_oriented_coordinates_with_reference(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            config = {'aligned_srgb_confirmed': True, 'regions': {'top': [0, 0, 8, 8]}}
            exif = Image.Exif()
            exif[274] = 6
            for role, level in [('st_a', 40), ('st_b', 40), ('slot_a', 80), ('slot_b', 80)]:
                config[role] = role + '.jpg'
                image = Image.new('RGB', (16, 8), (200,) * 3)
                image.paste((level,) * 3, (0, 0, 8, 8))
                image.save(root / config[role], exif=exif, quality=100)
            config['reference'] = 'ref.png'
            Image.new('RGB', (8, 16), (75,) * 3).save(root / 'ref.png')
            manifest = root / 'pair.json'
            manifest.write_text(json.dumps(config))
            report = review(manifest)
            self.assertEqual(report['oriented_size'], [8, 16])
            self.assertEqual(report['regions']['top']['median_rgb8']['st_a'], [40] * 3)
            self.assertIs(report['regions']['top']['reference_direction_agrees'], True)
            self.assertEqual(report['manifest_sha256'], hashlib.sha256(manifest.read_bytes()).hexdigest())
            for role, source in report['sources'].items():
                self.assertEqual(source['sha256'], hashlib.sha256((root / config[role]).read_bytes()).hexdigest())

    def test_actual_image_sequence_and_negative_controls(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            config = {'aligned_srgb_confirmed': True, 'regions': {'grey': [0, 0, 16, 16]}}
            for role, level in (('st_a', 80), ('st_b', 81), ('slot_a', 99), ('slot_b', 100), ('reference', 110)):
                filename = role + ('.png' if role == 'reference' else '.jpg')
                config[role] = filename
                Image.new('RGB', (16, 16), (level,) * 3).save(root / filename)
            manifest = root / 'pair.json'
            def read():
                manifest.write_text(json.dumps(config))
                return review(manifest)['regions']['grey']
            self.assertIs(read()['reference_direction_agrees'], True)
            Image.new('RGB', (16, 16), (60,) * 3).save(root / config['reference'])
            self.assertIs(read()['reference_direction_agrees'], False)
            Image.new('RGB', (16, 16), (80,) * 3).save(root / config['slot_b'])
            self.assertIsNone(read()['reference_direction_agrees'])
            config['regions']['grey'][2] = 17
            with self.assertRaises(ValueError): read()
            config['slot_b'] = config['st_a']
            with self.assertRaisesRegex(ValueError, 'distinct'): read()
