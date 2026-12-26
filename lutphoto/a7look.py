"""Offline A7Look envelope inspection, never a converter or camera importer.

Format reference: QAQLeonard/a7c2-tools, e86ff3de, looktool/lookfile.py.
This independent inspector checks the envelope and signed table only. Native
stages and attachments remain opaque; recognizing their schema is not validating
their contents. No upstream runtime, numerical model or device code is imported.
"""
import base64
import hashlib
import json
import math
from pathlib import Path

SCHEMA = 'a7c2-offline-a7look-inspection/1'
UPSTREAM = 'e86ff3de980cdf38a1282637e7e94ce3b0f956ec'
MAX_BYTES = 16 * 1024 * 1024
TABLE_BYTES = 1215
FORMATS = ('a7c2-creative-look/1', 'a7c2-creative-look/2')
COMPONENTS = {
    'native_photo': 'a7c2-native-photo-relative/1',
    'edit_native': 'a7c2-edit-native-fit/1',
    'raw_profile': 'a7c2-source-DCP-version/1',
    'menu_icon': 'a7c2-menu-icon/1',
}
KNOWN_KEYS = {
    'schema', 'name', 'target', 'base', 'table_format', 'table_base64',
    'method', 'attribution', 'validation', 'source_reference', *COMPONENTS,
}


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate A7Look JSON key')
        result[key] = value
    return result


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('Nonfinite A7Look JSON number')
    return number


def _constant(value):
    raise ValueError('Nonfinite A7Look JSON constant')


def inspect_bytes(raw):
    """Report required capabilities without extracting or reducing a look.

Exit-policy callers may use table_only_representation, but it is never an
installation, provenance, numerical-fit or full-document validation result.
"""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError('A7Look must be a nonempty file of at most 16 MiB')
    try:
        doc = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_unique,
                         parse_constant=_constant, parse_float=_finite)
    except (UnicodeError, RecursionError, json.JSONDecodeError) as exc:
        raise ValueError('Invalid A7Look JSON encoding or structure') from exc
    if not isinstance(doc, dict) or doc.get('schema') not in FORMATS:
        raise ValueError('Expected A7Look creative-look/1 or creative-look/2')
    if doc.get('target') != {'model': 'ILCE-7CM2', 'firmware': '2.01'} or doc.get('base') != 'ST':
        raise ValueError('A7Look requires explicit ILCE-7CM2, firmware 2.01 and base ST')
    name = doc.get('name')
    try:
        valid_name = (isinstance(name, str) and 1 <= len(name.encode('utf-8')) <= 63
                      and not any(ord(c) < 32 or ord(c) == 127 for c in name))
    except UnicodeError as exc:
        raise ValueError('Invalid A7Look name encoding') from exc
    if not valid_name:
        raise ValueError('A7Look name requires 1..63 UTF-8 bytes without controls')
    if doc.get('table_format') != 'native-5x9x9-s7-planar':
        raise ValueError('Unsupported A7Look correction table format')
    encoded = doc.get('table_base64')
    if not isinstance(encoded, str) or len(encoded) != 4 * (TABLE_BYTES // 3):
        raise ValueError('A7Look table must encode exactly 1215 bytes')
    try:
        table = base64.b64decode(encoded, validate=True)
    except (ValueError, UnicodeError) as exc:
        raise ValueError('Invalid A7Look table base64') from exc
    if len(table) != TABLE_BYTES or any(64 <= byte < 192 for byte in table):
        raise ValueError('A7Look table requires signed 7-bit values (-64..63)')

    present = {key for key in COMPONENTS if doc.get(key) is not None}
    if doc['schema'] == FORMATS[1]:
        if 'edit_native' not in present or 'native_photo' in present:
            raise ValueError('A7Look /2 requires edit_native and forbids native_photo')
    elif 'edit_native' in present:
        raise ValueError('edit_native requires A7Look /2')
    parts = []
    reasons = []
    for key in sorted(present):
        value = doc[key]
        if not isinstance(value, dict) or value.get('schema') != COMPONENTS[key]:
            raise ValueError('Unrecognized A7Look component schema: ' + key)
        # Only a small digest/descriptor leaves this inspection. Embedded DCPs,
        # icons and parameter arrays are neither emitted nor decoded/executed.
        try:
            content = json.dumps(value, sort_keys=True, ensure_ascii=True,
                                 allow_nan=False, separators=(',', ':')).encode('ascii')
        except RecursionError as exc:
            raise ValueError('A7Look component nesting is too deep') from exc
        parts.append({'field': key, 'schema': COMPONENTS[key],
                      'sha256': _sha(content), 'contents_validated': False})
        if key in ('native_photo', 'edit_native', 'menu_icon'):
            reasons.append(key + '_backend_not_integrated')
    if doc.get('source_reference') is not None:
        if not isinstance(doc['source_reference'], dict):
            raise ValueError('A7Look source_reference must be an object')
        parts.append({'field': 'source_reference', 'contents_validated': False})
    extra = sorted(set(doc) - KNOWN_KEYS)
    if extra:
        reasons.append('unreviewed_top_level_fields')
    return {
        'schema': SCHEMA, 'reference_commit': UPSTREAM,
        'input_sha256': _sha(raw), 'input_bytes': len(raw),
        'look_schema': doc['schema'], 'name': name, 'target': doc['target'],
        'base': 'ST', 'table_bytes': len(table), 'table_sha256': _sha(table),
        'checked_scope': 'envelope-and-signed-table-only',
        'components': parts, 'unreviewed_fields': extra,
        'table_only_representation': not reasons, 'blocking_reasons': reasons,
        'full_document_validated': False, 'local_import_available': False,
        'camera_compatibility_verified': False, 'camera_io': False,
        'source_validation_claims_trusted': False,
    }


def inspect_file(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    return inspect_bytes(raw)
