"""Independently packed array defaults and actual-size offline scope bounds."""
from copy import deepcopy
from dataclasses import replace
import json
import struct
import unittest
from unittest.mock import patch

from lutphoto import bk4 as b, customcontracts as c, settingsbinding as s
from research.tests import test_settingsbinding as fixture_binding

ARRAY = 0x02cf0401
COUNT = 0x003e000c


def packed(rows, variable=()):
    """Own encoder: one supplied default, without deriving its length."""
    groups = {}
    for key in rows: groups[key >> 16] = max(groups.get(key >> 16, 0), (key & 65535) + 1)
    subsystems = max(groups) + 1; properties = sum(groups.values())
    table = 256 + 6 * subsystems; data_at = table + 6 * properties
    raw = bytearray(data_at); cells = {}; first = 0
    for i in range(properties): struct.pack_into('<HI', raw, table + i * 6, 0, 0xffffffff)
    for group in range(subsystems):
        number = groups.get(group, 0); struct.pack_into('<HI', raw, 256 + group * 6, number, first)
        for local in range(number):
            key = group << 16 | local
            if key not in rows: continue
            value = rows[key]; start = len(raw); size = len(value.data)
            if key in variable:
                code = 0; raw.extend(struct.pack('<HH', size, value.max_size))
            elif size >= 255:
                code = 255; raw.extend(struct.pack('<H', size))
            else: code = size
            raw.extend(value.data); raw.extend(bytes(value.max_size - size))
            if value.reset_data is not None: raw.extend(value.reset_data)
            cells[key] = table + (first + local) * 6
            struct.pack_into('<HI', raw, cells[key], value.attr, code << 24 | start)
        first += number
    raw[12:16] = b'BK4\0'
    for at, value in ((16, subsystems), (20, properties), (24, data_at), (28, len(raw) - data_at)):
        struct.pack_into('<I', raw, at, value)
    return checksum(raw), cells


def checksum(raw):
    raw = bytearray(raw)
    struct.pack_into('<I', raw, 32, sum(raw[:32]) + sum(raw[36:]))
    return bytes(raw)


def rows(width=1, count=13):
    return {COUNT: b.Property(1, bytes([count - 1]), None, 1),
            ARRAY: b.Property(192, b'a' * (width * count), b'R' * width, width * count),
            ARRAY + 1: b.Property(96, b'Z' * width, b'D' * width, width)}


class ArrayResetTests(unittest.TestCase):
    def test_one_default_per_array_and_adjacent_scalar_remains_distinct(self):
        for width in (1, 4, 20):
            values = rows(width); raw, _ = packed(values)
            self.assertEqual(dict(b.parse_image(raw).records), values)
            self.assertEqual(raw, bytes(raw))

    def test_missing_wrong_count_type_attribute_or_extent_rejected(self):
        for counter in (None, b.Property(0, b'\x0c', None, 1),
                        b.Property(1, b'\x0c\0', None, 2), b.Property(1, b'\x0c', None, 2)):
            values = rows()
            if counter is None: del values[COUNT]
            else: values[COUNT] = counter
            raw, _ = packed(values, variable=(COUNT,) if counter and counter.max_size == 2 and len(counter.data) == 1 else ())
            with self.assertRaisesRegex(ValueError, 'array count'): b.parse_image(raw)

    def test_array_nondivisibility_too_short_and_variable_length_rejected(self):
        for size, variable in ((12, False), (14, False), (13, True)):
            values = rows(); values[ARRAY] = b.Property(192, b'A' * size, b'R', size)
            raw, _ = packed(values, variable=(ARRAY,) if variable else ())
            with self.assertRaisesRegex(ValueError, 'array element'): b.parse_image(raw)

    def test_count_one_allows_firmware_variable_case_and_full_default(self):
        values = rows(4, 1); values[ARRAY] = replace(values[ARRAY], max_size=6)
        raw, _ = packed(values, variable=(ARRAY,))
        self.assertEqual(dict(b.parse_image(raw).records), values)

    def test_real_overlap_with_default_or_current_still_rejected(self):
        original, cells = packed(rows(4))
        at = struct.unpack_from('<I', original, cells[ARRAY] + 2)[0] & 0xffffff
        for offset in (0, 51, 52, 55):
            raw = bytearray(original)
            struct.pack_into('<I', raw, cells[ARRAY + 1] + 2, 4 << 24 | at + offset)
            with self.assertRaisesRegex(ValueError, 'Overlapping'): b.parse_image(checksum(raw))

    def test_array_default_cannot_read_past_image(self):
        values = rows(4); del values[ARRAY + 1]
        raw, _ = packed(values); raw = bytearray(raw[:-1])
        struct.pack_into('<I', raw, 28, struct.unpack_from('<I', raw, 28)[0] - 1)
        with self.assertRaisesRegex(ValueError, 'reset'): b.parse_image(checksum(raw))

    def test_count_storage_must_be_disjoint_too(self):
        raw, cells = packed(rows()); raw = bytearray(raw)
        at = struct.unpack_from('<I', raw, cells[ARRAY] + 2)[0] & 0xffffff
        raw[at] = 12
        struct.pack_into('<I', raw, cells[COUNT] + 2, 1 << 24 | at)
        with self.assertRaisesRegex(ValueError, 'Overlapping'): b.parse_image(checksum(raw))

    def test_historical_projection_keeps_original_reset_inference(self):
        values = rows(); values[ARRAY + 2] = b.Property(0, b'padding-data', None, 12)
        raw, _ = packed(values)
        self.assertEqual(len(b.parse_image(raw).records[ARRAY].reset_data), 1)
        old = b._parse_image(raw, readonly_scope=True)
        self.assertEqual(len(old.records[ARRAY].reset_data), 13)

    def test_real_default_change_is_detected_by_downstream_binding(self):
        fixture = fixture_binding.SettingsBindingTests(methodName='runTest'); fixture.setUp(); self.addCleanup(fixture.doCleanups)
        values = {**fixture.ap, **rows(4)}
        raw = packed(values)[0] + packed(fixture.cp)[0]
        before, scope, _ = s._snapshot_bytes(raw, {'AP': 0, 'CP': 1})
        bindings = s.p._descriptor_bindings(fixture.ap_path.read_bytes(), [1], fixture.policy)
        s._check_values(bindings, before, before, scope, scope)
        values[ARRAY] = replace(values[ARRAY], reset_data=b'FAIL')
        after, after_scope, _ = s._snapshot_bytes(packed(values)[0] + packed(fixture.cp)[0], {'AP': 0, 'CP': 1})
        with self.assertRaisesRegex(ValueError, 'reset'): s._check_values(bindings, before, after, scope, after_scope)


class RealSizeContractTests(unittest.TestCase):
    def capsule(self):
        value = c.synthetic_settings()
        for name in ('ram_before', 'saved_before', 'ram_after', 'saved_after'):
            ap = {f'{0x02cf0000 + i:08x}': {'attr': 0, 'data': 'ab' * 25} for i in range(6553)}
            ap.update({key: row for key, row in value[name]['AP'].items() if key.startswith('02cf')})
            value[name]['AP'] = ap
        return value

    def test_four_actual_count_scopes_fit_bounded_json_and_detect_unselected_change(self):
        value = self.capsule(); raw = json.dumps(value, separators=(',', ':')).encode()
        self.assertGreater(len(raw), 2 * 1024 * 1024); self.assertLess(len(raw), c.MAX_JSON)
        self.assertEqual(len(c.snapshot(value['ram_before'])[0]), 6553)
        self.assertEqual(c.settings_contract(c.decode_json(raw))['expected_fields'], 1)
        value['saved_after']['AP']['02cf1000']['data'] = 'ff' * 25
        with self.assertRaises(ValueError): c.settings_contract(value)

    def test_record_byte_and_json_limits_remain_enforced(self):
        value = self.capsule()['ram_before']; too_many = deepcopy(value)
        too_many['AP'] = {f'{i:08x}': {'attr': 0, 'data': '00'} for i in range(c.MAX_RECORDS + 1)}
        with self.assertRaisesRegex(ValueError, 'Too many'): c.snapshot(too_many)
        with patch.object(c, 'MAX_SETTINGS_COPY', 100), self.assertRaisesRegex(ValueError, 'copy budget'): c.snapshot(value)
        with self.assertRaisesRegex(ValueError, 'bounded JSON'): c.decode_json(b' ' * (c.MAX_JSON + 1))


if __name__ == '__main__': unittest.main()
