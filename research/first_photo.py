"""Freeze the three Astia25% scene plans and measure twelve local JPEGs offline."""
import argparse
import json
from pathlib import Path
import sys

from PIL import Image
from lutphoto.cube import load_cube
from lutphoto.images import apply_photo
from lutphoto.io import write_bytes_new
from lutphoto.nativefit import description, file_digest, json_bytes, read_json
from research import photo_patch_review as patches

CUBE_SHA256 = 'a0319ecc6b1ada52233181649ecb4f303430ed98463efa5335730891b30d04e2'
SCENES = {'portrait': ('skin', 'grey'), 'colors': ('blue', 'green'), 'range': ('highlight', 'shadow')}
ROLES = patches.ROLES[:-1]
EXIF = {33434: 'exposure', 33437: 'aperture', 34855: 'iso', 37386: 'focal_length', 41987: 'white_balance'}


def templates():
    plan = {'schema': 'astia25-first-photo/1', 'cube_sha256': CUBE_SHA256,
            'reviewer': '', 'visual_criteria': '', 'scenes': {}}
    shots = {'plan_sha256': '', 'scenes': {}}
    for name, labels in SCENES.items():
        plan['scenes'][name] = {'lighting': '', 'settings': '', 'regions': {key: [] for key in labels}}
        shots['scenes'][name] = {'aligned_srgb_confirmed': False, 'stable_settings_and_scene': False,
                                **{key: f'{name}/{key}.jpg' for key in ROLES}}
    return plan, shots


def validate_plan(path):
    plan, digest = read_json(path)
    if (plan.get('schema') != 'astia25-first-photo/1' or plan.get('cube_sha256') != CUBE_SHA256
            or set(plan['scenes']) != set(SCENES)):
        raise ValueError('场景或 Astia25% 参考版本不符')
    for field in ('reviewer', 'visual_criteria'):
        description(plan[field], field)
    for name, labels in SCENES.items():
        scene = plan['scenes'][name]
        for field in ('lighting', 'settings'):
            description(scene[field], field)
        regions = scene['regions']
        if not isinstance(regions, dict) or set(regions) != set(labels):
            raise ValueError('预选区域不完整')
        for box in regions.values():
            if (not isinstance(box, list) or len(box) != 4 or any(type(n) is not int for n in box)
                    or not 0 <= box[0] < box[2] or not 0 <= box[1] < box[3]):
                raise ValueError('请填写拍前区域坐标')
        if regions[labels[0]] == regions[labels[1]]:
            raise ValueError('两个色块不能使用完全相同的区域')
    return plan, digest


def _settings(path):
    with Image.open(path) as image:
        if image.format != 'JPEG' or image.mode != 'RGB':
            raise ValueError('需要 RGB JPEG 原图')
        exif = image.getexif()
        nested = exif.get_ifd(0x8769) if 0x8769 in exif else {}
        return {label: str(nested.get(tag, exif.get(tag))) for tag, label in EXIF.items()
                if tag in nested or tag in exif}


def measure(plan_path, shots_path, cube_path, output):
    plan, digest = validate_plan(plan_path)
    shots, shot_digest = read_json(shots_path)
    if shots['plan_sha256'] != digest or set(shots['scenes']) != set(SCENES):
        raise ValueError('拍前方案摘要或拍摄组别不符')
    cube = load_cube(cube_path)
    if cube.sha256 != CUBE_SHA256:
        raise ValueError('参考 CUBE 与冻结版不符')
    inputs, seen = {}, set()
    for name, row in shots['scenes'].items():
        if set(row) != {*ROLES, 'aligned_srgb_confirmed', 'stable_settings_and_scene'}:
            raise ValueError('拍摄清单字段不符')
        if row['aligned_srgb_confirmed'] is not True or type(row['stable_settings_and_scene']) is not bool:
            raise ValueError('需要核对构图、色彩空间和场景稳定性')
        inputs[name] = {}
        for role in ROLES:
            path = (shots_path.parent / row[role]).resolve(strict=True)
            before = file_digest(path)
            if before in seen:
                raise ValueError('12 张 JPEG 中存在重复文件')
            seen.add(before)
            inputs[name][role] = (path, before, _settings(path))
    output.mkdir(mode=0o700)
    result = {'schema': 'astia25-first-photo-review/1', 'plan_sha256': digest,
              'shots_sha256': shot_digest, 'cube_sha256': cube.sha256, 'scenes': {},
              'slot_effect_accepted': None, 'visual_quality_accepted': None}
    repeated, aligned = [], []
    for name, files in inputs.items():
        row = shots['scenes'][name]
        reference = (output / (name + '.png')).resolve()
        rendering = apply_photo(cube, files['st_a'][0], reference, lut_space='srgb', assume_srgb=True)
        config = {'aligned_srgb_confirmed': True, 'regions': plan['scenes'][name]['regions'],
                  'reference': reference.name, **{key: str(item[0]) for key, item in files.items()}}
        pair = output / (name + '.private.json')
        write_bytes_new(pair, json_bytes(config))
        report = patches.review(pair)
        if any(report['sources'][key]['sha256'] != item[1] for key, item in files.items()):
            raise ValueError('测量期间原片发生变化')
        missing, drift = [], []
        for field in EXIF.values():
            values = [item[2][field] for item in files.values() if field in item[2]]
            if len(values) != len(files):
                missing.append(field)
            if len(set(values)) > 1:
                drift.append(field)
        valid = row['stable_settings_and_scene'] and not drift
        regions = list(report['regions'].values())
        if valid and any(region['repeatable_change'] for region in regions):
            repeated.append(name)
        if valid and any(region['reference_direction_agrees'] is True for region in regions):
            aligned.append(name)
        result['scenes'][name] = dict(report, rendering=rendering, eligible=valid,
                                     missing_exif=missing, differing_exif=drift)
    result.update(repeatable_scenes=repeated, direction_supported_scenes=aligned,
                  two_scene_repeatability_threshold_met=len(repeated) >= 2)
    write_bytes_new(output / 'review.private.json', json_bytes(result))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('init').add_argument('directory', type=Path)
    commands.add_parser('freeze').add_argument('plan', type=Path)
    review = commands.add_parser('measure', allow_abbrev=False)
    for field in ('plan', 'shots', 'cube', 'output'):
        review.add_argument('--' + field, required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'init':
            args.directory.mkdir(mode=0o700)
            for name, data in zip(('plan', 'shots'), templates()):
                write_bytes_new(args.directory / (name + '.private.json'), json_bytes(data))
            return 0
        if args.command == 'freeze':
            print(validate_plan(args.plan)[1])
            return 0
        result = measure(args.plan, args.shots, args.cube, args.output)
        print(json.dumps({k: result[k] for k in ('repeatable_scenes', 'direction_supported_scenes',
              'two_scene_repeatability_threshold_met', 'slot_effect_accepted', 'visual_quality_accepted')}))
        return 0
    except (ValueError, OSError, KeyError, TypeError, AttributeError, Image.DecompressionBombError) as error:
        reason = str(error) if type(error) is ValueError else type(error).__name__
        print('首拍检查未完成：' + reason, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
