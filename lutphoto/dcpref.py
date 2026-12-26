"""Computer-only DCP look-stage conversion; not a RAW renderer or device tool.

QAQLeonard's unchanged v2.1 renderer and inverse ST model are used explicitly.
Donor matrices, HueSat calibration and A7Look stages are not applied.
"""
import argparse
import math
from pathlib import Path
import struct
import sys
import tempfile

import numpy as np

from ._vendor.sonylooks import calibration
from .cube import evaluate, parse_cube
from .native_metrics import compare
from .nativefit import (SCHEMA as PROJECT, UPSTREAM, description, digest, integer,
                        json_bytes, limits, local_path, publish, read_json)

SCHEMA = 'a7c2-offline-dcp-reference/1'
MAX_DCP = 8 * 1024 * 1024
MAX_TAGS = 256
MAX_CURVE_POINTS = 4096
USED_TAGS = (50940, 50981, 50982, 51108)
SPEC_KEYS = {'schema', 'profile', 'calibration', 'attribution', 'exposure_stops',
             'exposure_evidence', 'domain_policy', 'cube_size', 'seed',
             'training_samples', 'conversion_thresholds', 'fit_thresholds'}


def _renderer():
    # Optional SciPy stays out of ordinary CUBE and camera imports.
    from ._vendor.sonylooks import references
    return references


def profile_bytes(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(MAX_DCP + 1)
    if len(raw) > MAX_DCP:
        raise ValueError('DCP exceeds 8 MiB')
    return raw


def check_container(raw):
    """Bound copies before the unchanged upstream TIFF parser/renderer runs."""
    if len(raw) < 8 or len(raw) > MAX_DCP or raw[:2] not in (b'II', b'MM'):
        raise ValueError('Bounded classic TIFF DCP required')
    endian = '<' if raw[:2] == b'II' else '>'
    magic, offset = struct.unpack_from(endian + 'HI', raw, 2)
    if magic not in (42, 0x4352) or offset < 8 or offset + 2 > len(raw):
        raise ValueError('Unsupported TIFF header or IFD offset')
    count = struct.unpack_from(endian + 'H', raw, offset)[0]
    end = offset + 2 + 12 * count + 4
    if not 1 <= count <= MAX_TAGS or end > len(raw):
        raise ValueError('Truncated or oversized DCP tag directory')
    if struct.unpack_from(endian + 'I', raw, end - 4)[0] != 0:
        raise ValueError('Chained DCP IFDs are not supported')
    sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8, 11: 4, 12: 8}
    total, seen = 0, set()
    for i in range(count):
        tag, typ, length, pointer = struct.unpack_from(endian + 'HHII', raw, offset + 2 + i * 12)
        if tag in seen or typ not in sizes or length == 0:
            raise ValueError('Duplicate tag, unsupported type or empty payload')
        seen.add(tag)
        size = length * sizes[typ]
        total += size
        if total > MAX_DCP or (size > 4 and
                (pointer < 8 or pointer + size > len(raw) or (pointer < end and pointer + size > offset))):
            raise ValueError('DCP payload bounds or allocation budget exceeded')
        if tag == 50940 and (typ != 11 or length % 2 or not 4 <= length <= MAX_CURVE_POINTS * 2):
            raise ValueError('Bounded float tone-curve pairs required')
    if 51108 in seen and 50981 not in seen:
        raise ValueError('LookTable encoding without LookTable')
    return sorted(seen)


def load_profile(raw):
    tags = check_container(raw)
    # Freeze the one bounded read: upstream's path reader sees only our copy.
    with tempfile.TemporaryDirectory(prefix='a7c2-dcp-reference-') as temporary:
        path = Path(temporary) / 'input.dcp'
        path.write_bytes(raw)
        profile = _renderer().DcpLook(path)
    if profile.sha256 != digest(raw):
        raise ValueError('Frozen DCP differs')
    return profile, tags


def _thresholds(value):
    if not isinstance(value, dict) or set(value) != {'max_rgb_mae', 'max_delta_e76_p95'}:
        raise ValueError('Explicit RGB MAE and Delta E76 P95 thresholds required')
    for number in value.values():
        if type(number) not in (int, float) or not math.isfinite(number) or number <= 0:
            raise ValueError('Positive finite thresholds required')
    return value


class Reference:
    def __init__(self, profile, model, stops, policy, strength=1.0):
        self.profile, self.model, self.stops, self.policy = profile, model, stops, policy
        self.strength = strength
        self.rows_evaluated = self.input_clipped_rows = 0

    def __call__(self, rgb):
        rgb = np.asarray(rgb, dtype=float)
        if rgb.ndim != 2 or rgb.shape[1] != 3 or not np.isfinite(rgb).all() or np.any((rgb < 0) | (rgb > 1)):
            raise ValueError('Normalized finite ST RGB rows required')
        linear = calibration.inverse_st(rgb, self.model)
        exposed = linear * 2 ** self.stops
        if not np.isfinite(exposed).all():
            raise ValueError('Nonfinite inverse ST output')
        clipped = int(np.count_nonzero(np.any((exposed < 0) | (exposed > 1), axis=1)))
        if clipped and self.policy == 'reject':
            raise ValueError('Inverse ST/exposure outside DCP 0..1 input domain')
        self.rows_evaluated += len(rgb)
        self.input_clipped_rows += clipped
        target = self.profile.render(linear, self.stops)
        # Explicit display-RGB blend with ST, not coefficient rescaling or a
        # claim that a partial-strength version equals the original profile.
        return target if self.strength == 1 else rgb * (1 - self.strength) + target * self.strength


def load_spec(path):
    path = Path(path)
    spec, spec_sha = read_json(path)
    if set(spec) - {'look_strength'} != SPEC_KEYS or spec.get('schema') != SCHEMA:
        raise ValueError('Exact explicit DCP reference specification required')
    strength = spec.get('look_strength', 1.0)
    if type(strength) not in (int, float) or not math.isfinite(strength) or not 0 < strength <= 1:
        raise ValueError('Look strength must be finite, greater than zero and at most one')
    for key in ('attribution', 'exposure_evidence'):
        description(spec[key], key)
    stops = spec['exposure_stops']
    if type(stops) not in (int, float) or not math.isfinite(stops) or not -8 <= stops <= 8:
        raise ValueError('Explicit finite exposure -8..8 stops required')
    if spec['domain_policy'] not in ('reject', 'clip-and-report'):
        raise ValueError('Explicit reject or clip-and-report policy required')
    integer(spec['cube_size'], 2, 65, 'cube_size')
    integer(spec['seed'], 0, 2 ** 32 - 1, 'seed')
    integer(spec['training_samples'], 512, 50000, 'training_samples')
    for key in ('conversion_thresholds', 'fit_thresholds'):
        _thresholds(spec[key])
    model, model_sha = read_json(local_path(path.parent, spec['calibration']))
    description(model.get('evidence'), 'inverse ST model evidence')
    if model.get('full_camera_characterization') is not False:
        raise ValueError('Explicit provisional model required')
    if not isinstance(model.get('inverse_axis'), list) or not 2 <= len(model['inverse_axis']) <= MAX_CURVE_POINTS:
        raise ValueError('Bounded explicit inverse ST model required')
    calibration.validate(model, require_inverse=True)
    raw = profile_bytes(local_path(path.parent, spec['profile']))
    profile, tags = load_profile(raw)
    reference = Reference(profile, model, stops, spec['domain_policy'], strength)
    return spec, spec_sha, model, model_sha, reference, len(raw), tags


def convert(spec_path, directory):
    directory = Path(directory)
    if directory.exists() or directory.is_symlink():
        raise ValueError('Output directory already exists')
    spec, spec_sha, model, model_sha, reference, source_size, tags = load_spec(spec_path)
    size = spec['cube_size']
    # CUBE order: red fastest, then green, then blue.
    grid = np.indices((size, size, size)).reshape(3, -1).T[:, ::-1] / (size - 1)
    values = np.concatenate([reference(grid[i:i + 8192]) for i in range(0, len(grid), 8192)])
    if not np.isfinite(values).all() or np.any((values < 0) | (values > 1)):
        raise ValueError('DCP renderer did not return normalized sRGB')
    header = f'TITLE "DCP look-stage approximation"\nLUT_3D_SIZE {size}\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n'
    # Seven decimals keep size 65 within the existing 8 MiB CUBE limit.
    raw_cube = (header + ''.join(' '.join(f'{x:.7f}' for x in row) + '\n' for row in values)).encode()
    cube = parse_cube(raw_cube)
    rng = np.random.default_rng(spec['seed'] ^ 0xDCC0201)
    probes = {'random': rng.uniform(0, 1, (8192, 3)),
              'gray': np.repeat(np.linspace(0, 1, 513)[:, None], 3, axis=1),
              'corners': np.indices((2, 2, 2)).reshape(3, -1).T.astype(float)}
    scores = {name: {**compare(evaluate(cube, rows), reference(rows)), 'samples': len(rows)}
              for name, rows in probes.items()}
    passed = all(limits(score, spec['conversion_thresholds'])['passed'] for score in scores.values())
    model_bytes = json_bytes(model)
    vendor = Path(calibration.__file__).parent
    report = {
        'schema': 'a7c2-offline-dcp-conversion/1', 'upstream_commit': UPSTREAM,
        'specification_sha256': spec_sha, 'source_dcp_bytes': source_size,
        'source': {**reference.profile.inventory(), 'attribution': spec['attribution'],
                   'all_tag_ids': tags, 'unused_tag_ids': [tag for tag in tags if tag not in USED_TAGS]},
        'model': {'source_sha256': model_sha, 'exported_sha256': digest(model_bytes), 'file': 'model.json',
                  'evidence': model['evidence'], 'characterizes_importing_camera': False},
        'renderer_files': {name: digest((vendor / name).read_bytes())
                           for name in ('references.py', 'color.py', 'calibration.py')},
        'runtime_versions': {'numpy': np.__version__, 'scipy': __import__('scipy').__version__},
        'exposure_stops': spec['exposure_stops'], 'exposure_evidence': spec['exposure_evidence'],
        'look_strength': reference.strength, 'strength_domain': 'encoded sRGB blend with input ST before refitting',
        'input_space': 'sony-st-srgb', 'working_space': 'linear-prophoto-d50', 'output_space': 'srgb',
        'cube': {'file': 'reference.cube', 'size': size, 'bytes': len(raw_cube), 'sha256': cube.sha256},
        'clipping': {'input_policy': spec['domain_policy'], 'inverse_exposure_rows': reference.input_clipped_rows,
                     'rows_evaluated': reference.rows_evaluated,
                     'renderer_internal_hsv_tone_and_srgb_clipping': 'unchanged upstream; counts not measured'},
        'conversion_error': scores, 'validation_seed': spec['seed'] ^ 0xDCC0201,
        'conversion_acceptance': {'thresholds_declared_before_sampling': spec['conversion_thresholds'],
                                  'passed': passed, 'scope': 'sampled CUBE interpolation vs look-stage renderer only'},
        'project_exported': passed, 'full_adobe_renderer': False,
        'actual_camera_accuracy_verified': False, 'device_integration_enabled': False,
        'a7look_compatibility_verified': False,
    }
    report_bytes = json_bytes(report)
    project = {'schema': PROJECT, 'base': 'ST', 'calibration': 'model.json',
               'seed': spec['seed'], 'training_samples': spec['training_samples'],
               'source': {'type': 'cube', 'path': 'reference.cube', 'input_space': 'sony-st-srgb',
                          'output_space': 'srgb', 'domain_policy': 'reject', 'attribution': spec['attribution']},
               'thresholds': spec['fit_thresholds'],
               'dcp_conversion': {'report': 'conversion.json', 'sha256': digest(report_bytes),
                                  'look_stage_approximation_only': True}}
    files = {'reference.cube': lambda f: f.write(raw_cube), 'model.json': lambda f: f.write(model_bytes),
             'conversion.json': lambda f: f.write(report_bytes)}
    if passed:
        files['project.json'] = lambda f: f.write(json_bytes(project))
    publish(directory, files)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--spec', required=True, type=Path)
    parser.add_argument('--directory', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = convert(args.spec, args.directory)
        print(json_bytes({'conversion_passed': result['conversion_acceptance']['passed'],
                          'project_exported': result['project_exported'],
                          'actual_camera_accuracy_verified': False,
                          'device_integration_enabled': False}).decode(), end='')
        return 0
    except ImportError:
        print('DCP conversion stopped: install requirements-dcp.txt in the research environment', file=sys.stderr)
    except (ValueError, OSError, KeyError, TypeError, struct.error, np.linalg.LinAlgError):
        print('DCP conversion stopped: invalid input or incomplete output; preserve any existing result', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
