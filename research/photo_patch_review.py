"""Measure preselected patches in four paired JPEGs and a frozen reference PNG.

The input JSON names st_a, slot_a, st_b, slot_b, reference, and a mapping
regions of unique names to [left, top, right, bottom] pixel rectangles.
Images must already be aligned and in encoded sRGB, as recorded by the user.
"""
import argparse
import json
import math
from pathlib import Path

from PIL import Image, ImageStat
from lutphoto.images import read_srgb
from lutphoto.io import write_bytes_new
from lutphoto.nativefit import file_digest, read_json

ROLES = ('st_a', 'slot_a', 'st_b', 'slot_b', 'reference')


def difference(left, right):
    return [x - y for x, y in zip(left, right)]


def same_direction(left, right):
    return sum(x * y for x, y in zip(left, right)) > 0


def measure(vectors):
    first = difference(vectors['slot_a'], vectors['st_a'])
    second = difference(vectors['slot_b'], vectors['st_b'])
    reference = difference(vectors['reference'], vectors['st_a'])
    noise = max(math.dist(vectors['st_a'], vectors['st_b']),
                math.dist(vectors['slot_a'], vectors['slot_b']))
    repeatable = min(math.hypot(*first), math.hypot(*second)) > noise and same_direction(first, second)
    comparable = repeatable and math.hypot(*reference) > noise
    return {'median_rgb8': vectors, 'paired_changes': [first, second], 'reference_change': reference,
            'repeat_variation': noise, 'repeatable_change': repeatable,
            'reference_direction_agrees': (same_direction(first, reference) and
                                          same_direction(second, reference)) if comparable else None}


def review(manifest):
    config, manifest_digest = read_json(manifest)
    if config.get('aligned_srgb_confirmed') is not True:
        raise ValueError('Confirm registration and encoded sRGB before measurement')
    regions = config['regions']
    if not isinstance(regions, dict) or not 1 <= len(regions) <= 32:
        raise ValueError('Provide one to 32 preselected regions')
    paths = [(manifest.parent / config[role]).resolve(strict=True) for role in ROLES]
    if len({(p.stat().st_dev, p.stat().st_ino) for p in paths}) != len(paths):
        raise ValueError('Five distinct input files required')
    patches = {name: {} for name in regions}
    sources = {}
    size = None
    for role, path in zip(ROLES, paths):
        before = file_digest(path)
        with Image.open(path) as original:
            if original.format != ('PNG' if role == 'reference' else 'JPEG') or original.mode != 'RGB':
                raise ValueError('Expected original RGB JPEGs and an RGB reference PNG')
        photo, color = read_srgb(path, assume_srgb=True)
        with photo:
            if file_digest(path) != before:
                raise ValueError('Photo changed while reading')
            sources[role] = {'sha256': before, 'color_interpretation': color}
            if size is not None and photo.size != size:
                raise ValueError('Image dimensions differ')
            size = photo.size
            for name, box in regions.items():
                if (not isinstance(box, list) or len(box) != 4 or any(type(n) is not int for n in box)
                        or not 0 <= box[0] < box[2] <= size[0] or not 0 <= box[1] < box[3] <= size[1]):
                    raise ValueError('Invalid preselected region: ' + name)
                with photo.crop(tuple(box)) as patch:
                    patches[name][role] = ImageStat.Stat(patch).median
    return {'schema': 'astia25-patch-review/2', 'manifest_sha256': manifest_digest,
            'sources': sources, 'oriented_size': list(size), 'regions': {n: {'box': regions[n], **measure(v)}
                                                           for n, v in patches.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = review(args.manifest)
    write_bytes_new(args.output, (json.dumps(result, indent=2) + '\n').encode())


if __name__ == '__main__':
    main()
