"""Synthetic shared bytes, never body values or USB access."""
import struct
import unittest

from lutphoto import bk4 as b, capturescope as s, capturehost as h
from research.tests.test_capturescope import pointer
from research.tests.test_identity_shared_storage import checksum
from research.tests.test_captureidentity import SERIAL

ARRAY, TELEMETRY = 0x02cf0b6c, 0x02cf0b6e


def fixture():
    props = {ARRAY: b.Property(192, b'a' * 13, b'r' * 13, 13),
             TELEMETRY: b.Property(64, b't' * 4, b'z' * 4, 4),
             0x02cf0001: b.Property(64, b'ABCD', b'EFGH', 4),
             0x00e70003: b.Property(0, SERIAL, None, 4)}
    raw = bytearray(b.fixture_image(props))
    at = struct.unpack_from('<I', raw, pointer(raw, ARRAY))[0] & 0xffffff
    struct.pack_into('<I', raw, pointer(raw, TELEMETRY), (4 << 24) | (at + 16))
    cp = {k: b.Property(0, b'fixed', None, 5) for k in b.c.devicesettings.PROTECTED}
    return checksum(raw) + bytes(16) + b.fixture_image(cp)


def edit(raw, fn):
    _, size = b.image_header(raw, 0)
    first = bytearray(raw[:size]); fn(first)
    return checksum(first) + raw[size:]


def change(raw, at):
    def mutate(first): first[at] ^= 1
    return edit(raw, mutate)


class AliasTests(unittest.TestCase):
    def setUp(self):
        self.raw = fixture()
        self.at = struct.unpack_from('<I', self.raw, pointer(self.raw, ARRAY))[0] & 0xffffff

    def digest(self, raw): return s.inspect(raw)['positional_sha256']

    def test_exact_four_telemetry_bytes_no_longer_compare_twice(self):
        original = self.raw
        for offset in range(16, 20):
            after = change(self.raw, self.at + offset)
            self.assertEqual(self.digest(self.raw), self.digest(after))
            self.assertNotEqual(h._scope_images(b._snapshot_scope(self.raw)),
                                h._scope_images(b._snapshot_scope(after)))
        self.assertEqual(self.raw, original)
        self.assertEqual(s.inspect(self.raw)['telemetry_aliases'],
                         [{'image_index': 0, 'property_id': '02cf0b6c',
                           'reset_offset': self.at + 13, 'excluded_offset': self.at + 16, 'excluded_bytes': 4}])
        with self.assertRaises(ValueError): b.parse_snapshot(self.raw)

    def test_all_other_owner_and_reset_bytes_still_compared(self):
        for offset in list(range(16)) + list(range(20, 26)):
            self.assertNotEqual(self.digest(self.raw), self.digest(change(self.raw, self.at + offset)))

    def test_other_scoped_values_and_resets_still_compared(self):
        at = struct.unpack_from('<I', self.raw, pointer(self.raw, 0x02cf0001))[0] & 0xffffff
        for offset in range(8):
            self.assertNotEqual(self.digest(self.raw), self.digest(change(self.raw, at + offset)))

    def test_unknown_attribute_size_or_relative_offset_rejected(self):
        mutations = [lambda raw: struct.pack_into('<H', raw, pointer(raw, ARRAY) - 2, 64),
                     lambda raw: struct.pack_into('<H', raw, pointer(raw, TELEMETRY) - 2, 192),
                     lambda raw: struct.pack_into('<I', raw, pointer(raw, ARRAY), (12 << 24) | self.at),
                     lambda raw: struct.pack_into('<I', raw, pointer(raw, TELEMETRY), (4 << 24) | (self.at + 17))]
        for mutate in mutations:
            with self.assertRaises(ValueError): self.digest(edit(self.raw, mutate))

    def test_additional_scoped_alias_is_not_ignored(self):
        for reset in (False, True):
            def mutate(raw):
                at = self.at + (12 if reset else 16)
                struct.pack_into('<I', raw, pointer(raw, 0x02cf0001), (4 << 24) | at)
            with self.assertRaises(ValueError): self.digest(edit(self.raw, mutate))

    def test_moving_same_data_binds_addresses_to_comparison(self):
        _, size = b.image_header(self.raw, 0)
        first = bytearray(self.raw[:size]); new_at = len(first)
        first.extend(first[self.at:self.at + 26])
        struct.pack_into('<I', first, 28, struct.unpack_from('<I', first, 28)[0] + 26)
        struct.pack_into('<I', first, pointer(first, ARRAY), (13 << 24) | new_at)
        struct.pack_into('<I', first, pointer(first, TELEMETRY), (4 << 24) | (new_at + 16))
        moved = checksum(first) + self.raw[size:]
        self.assertNotEqual(self.digest(self.raw), self.digest(moved))

    def test_alias_removed_does_not_keep_normalized_hash(self):
        def mutate(raw):
            # The original stand-alone allocation remains after the array.
            struct.pack_into('<I', raw, pointer(raw, TELEMETRY), (4 << 24) | (self.at + 26))
        unshared = edit(self.raw, mutate)
        self.assertEqual(s.inspect(unshared)['telemetry_aliases'], [])
        self.assertNotEqual(self.digest(self.raw), self.digest(unshared))

    def test_second_image_alias_rejected(self):
        _, size = b.image_header(self.raw, 0)
        other = self.raw[size + 16:]
        with self.assertRaises(ValueError): self.digest(other + bytes(16) + self.raw[:size])


if __name__ == '__main__': unittest.main()
