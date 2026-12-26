"""Independent runtime-report bytes and decoded maps; no USB or native execution."""
from copy import deepcopy
from dataclasses import replace
import struct
import unittest

from lutphoto import runtimebinding as q


def packet(slot=1, original=7, current=10):
    values = list(range(10)) + [0] * 8
    values[slot + 9] = original
    after = values[:]; after[slot + 9] = 0
    return struct.pack('<8sIIq6I36I', b'A7LBS001', 1, 1, 0, 16, 0,
                       current, current, (1 << (slot + 9)) if original else 0, 0, *values, *after)


def maps(slot=1):
    key = 0x02cf0cd0 + 2 * (slot - 1)
    prop = q.Property
    return {'AP': {key: prop(0x60, b'\x00', b'\x00', 1),
                   key + 1: prop(0xc0, bytes([7]) * 13, b'\x00', 13),
                   key + 2: prop(0x60, b'\x04', b'\x00', 1)},
            'CP': {0x0190000e: prop(8, b'\x01', None, 1)}}


class RuntimeBindingTests(unittest.TestCase):
    def test_six_slots_accept_exact_one_target_transition_and_noop(self):
        for slot in range(1, 7):
            for old in (0, 7, 11):
                result = q.parse_report(packet(slot, old), slot)
                self.assertEqual(result['before'][9 + slot], old)
                self.assertEqual(result['after'][9 + slot], 0)
                self.assertFalse(result['observation_origin_verified'])
                self.assertFalse(result['restore_verified'])

    def test_unknown_slots_and_nonimmutable_reports_rejected(self):
        for slot in (0, 7, True, '1', None):
            with self.assertRaises(ValueError): q.parse_report(packet(), slot)
        for raw in (packet()[:-1], packet() + b'X', bytearray(packet())):
            with self.assertRaises(ValueError): q.parse_report(raw, 1)

    def test_header_status_model_reserves_and_target_count_rejected(self):
        for offset, fmt, value in ((0, '<8s', b'OTHER001'), (8, '<I', 2), (12, '<I', 2),
                                   (16, '<q', -84), (24, '<I', 15), (28, '<I', 1), (44, '<I', 1)):
            raw = bytearray(packet()); struct.pack_into(fmt, raw, offset, value)
            with self.subTest(offset=offset), self.assertRaises(ValueError): q.parse_report(bytes(raw), 1)

    def test_current_unselected_values_target_mask_and_invalid_old_base_rejected(self):
        for offset, value in ((32, 18), (36, 11), (40, 0), (40, (1 << 10) | 1),
                              (120, 9), (120 + 10 * 4, 7), (48 + 10 * 4, 12)):
            raw = bytearray(packet()); struct.pack_into('<I', raw, offset, value)
            with self.subTest(offset=offset), self.assertRaises(ValueError): q.parse_report(bytes(raw), 1)

    def test_one_companion_accepts_only_selected_changed_elements_and_keeps_old_bytes(self):
        for slot in range(1, 7):
            before = maps(slot); after = deepcopy(before); key = 0x02cf0cd1 + 2 * (slot - 1)
            value = bytearray(after['AP'][key].data); value[0] = value[5] = 0
            after['AP'][key] = replace(after['AP'][key], data=bytes(value))
            result = q.array_transition(before, after, slot)
            self.assertEqual(result['changed_indices'], [0, 5])
            self.assertEqual(result['before'], (bytes([7]) * 13).hex())
            self.assertFalse(result['exact_array_inverse_available'])
            self.assertFalse(result['array_write_enabled'])
            self.assertEqual(before, maps(slot))

    def test_companion_extent_attributes_reset_and_capacity_must_match(self):
        for change in ({'attr': 0x40}, {'data': bytes(12)}, {'data': b'\x08' + bytes([7]) * 12},
                       {'reset_data': b'\x01'}, {'max_size': 14}):
            before = maps(); after = deepcopy(before)
            after['AP'][0x02cf0cd1] = replace(after['AP'][0x02cf0cd1], **change)
            with self.subTest(change=change), self.assertRaises(ValueError): q.array_transition(before, after, 1)
        before = maps(); before['AP'][0x02cf0cd1] = replace(before['AP'][0x02cf0cd1], attr=0x40)
        with self.assertRaises(ValueError): q.array_transition(before, deepcopy(before), 1)

    def test_missing_companion_and_unprepared_base_rejected_even_when_unchanged(self):
        for which in ('missing', 'not_ST', 'wrong_attr'):
            before = maps()
            if which == 'missing': del before['AP'][0x02cf0cd1]
            else: before['AP'][0x02cf0cd0] = replace(before['AP'][0x02cf0cd0], **(
                {'data': b'\x07'} if which == 'not_ST' else {'attr': 0x40}))
            with self.subTest(which=which), self.assertRaises(ValueError): q.array_transition(before, deepcopy(before), 1)

    def test_all_unselected_and_cp_data_metadata_and_inventory_changes_rejected(self):
        for chip, key in (('AP', 0x02cf0cd2), ('CP', 0x0190000e)):
            for fault in ('data', 'metadata', 'remove', 'insert'):
                before = maps(); after = deepcopy(before)
                if fault == 'remove': del after[chip][key]
                elif fault == 'insert': after[chip][1] = after[chip][key]
                else: after[chip][key] = replace(after[chip][key], **(
                    {'data': b'\x03'} if fault == 'data' else {'max_size': 77}))
                with self.subTest(chip=chip, fault=fault), self.assertRaises(ValueError): q.array_transition(before, after, 1)

    def test_complete_pair_distinguishes_live_base_and_array_inverse_gaps(self):
        before = {'ram': maps(), 'saved': maps()}
        result = q.inspect_sync(packet(original=0), 1, before, deepcopy(before))
        self.assertFalse(result['exact_inverse_requires_additional_work'])
        self.assertFalse(result['program_write_authorized'])
        self.assertFalse(result['restore_verified'])
        result = q.inspect_sync(packet(), 1, before, deepcopy(before))
        self.assertTrue(result['exact_inverse_requires_additional_work'])
        after = deepcopy(before)
        after['saved']['AP'][0x02cf0cd1] = replace(after['saved']['AP'][0x02cf0cd1], data=bytes(13))
        result = q.inspect_sync(packet(original=0), 1, before, after)
        self.assertEqual(result['arrays']['saved']['changed_indices'], list(range(13)))
        self.assertEqual(result['arrays']['ram']['changed_indices'], [])
        self.assertTrue(result['exact_inverse_requires_additional_work'])
        with self.assertRaises(ValueError): q.inspect_sync(packet(), 1, {'ram': maps()}, after)

    def test_unpinned_source_inventory_rejected_without_upstream_import(self):
        for sources in ({}, {name: b'own-not-upstream' for name in q.SOURCE_MEMBERS}):
            with self.assertRaises(ValueError): q.verify_sources(sources)


if __name__ == '__main__': unittest.main()
