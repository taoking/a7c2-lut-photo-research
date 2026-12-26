"""Synthetic immutable scopes only; no source/body/USB fixtures."""
import struct
import unittest
from unittest.mock import patch

from lutphoto import bk4 as b, capturescope as s, capturehost as h
from research.tests.test_identity_shared_storage import checksum


def pointer(raw, key):
    header, _ = b.image_header(raw, 0)
    _, first = b.ENTRY.unpack_from(raw, b.HEADER.size + (key >> 16) * b.ENTRY.size)
    return b.HEADER.size + header[4] * b.ENTRY.size + (first + (key & 0xffff)) * b.ENTRY.size + 2


def scoped_snapshot(*, shared=True, reset=False):
    props={0x02cf0001:b.Property(64 if reset else 0,b'ABCD',b'EFGH' if reset else None,4),
           0x02cf0002:b.Property(0,b'IJKL',None,4),
           0x00000000:b.Property(0,b'outside',None,7)}
    first=bytearray(b.fixture_image(props))
    if shared:
        value=struct.unpack_from('<I',first,pointer(first,0x02cf0001))[0]
        struct.pack_into('<I',first,pointer(first,0x02cf0002),value+1)
    cp={k:b.Property(0,b'CP',None,2) for k in b.c.devicesettings.PROTECTED}
    return checksum(first)+bytes(16)+b.fixture_image(cp)


class ScopeTests(unittest.TestCase):
    def test_valid_legacy_scope_hashes_unchanged(self):
        raw=b.synthetic_snapshot()
        self.assertEqual(s.inspect(raw)['positional_sha256'],h._scope(raw))

    def test_shared_read_scope_accepted_but_general_settings_rejected(self):
        for reset in (False,True):
            raw=scoped_snapshot(reset=reset);report=s.inspect(raw)
            self.assertEqual(len(report['positional_sha256']),2)
            self.assertEqual(report['images'][0]['active_properties'],2)
            for name in ('full_settings_parsed','chip_roles_verified','write_ranges_verified'):
                self.assertIs(report[name],False)
            with self.assertRaises(ValueError):b.parse_snapshot(raw)
            with self.assertRaises(ValueError):h._scope(raw)

    def test_out_of_scope_values_are_not_materialized(self):
        raw=scoped_snapshot();original=b.Property;copied=[]
        def capture(attr,data,reset,maximum):
            copied.append(data);return original(attr,data,reset,maximum)
        with patch.object(b,'Property',side_effect=capture):s.inspect(raw)
        self.assertNotIn(b'outside',copied)
        self.assertEqual(len(copied),2+len(b.c.devicesettings.PROTECTED))

    def test_copy_amplification_is_rejected_before_materialization(self):
        raw=scoped_snapshot(reset=True)
        with patch.object(b,'MAX_SCOPE_COPY',8),patch.object(b,'Property',side_effect=AssertionError('copied')):
            with self.assertRaises(ValueError):b._parse_image(raw,readonly_scope=True)

    def test_outside_scope_bad_pointer_and_subsystem_alias_rejected(self):
        raw=scoped_snapshot();_,size=b.image_header(raw,0)
        first=bytearray(raw[:size]);struct.pack_into('<I',first,pointer(first,0),0x01ffffff)
        with self.assertRaises(ValueError):s.inspect(checksum(first)+raw[size:])
        first=bytearray(raw[:size]);struct.pack_into('<HI',first,b.HEADER.size+b.ENTRY.size,1,0)
        with self.assertRaises(ValueError):s.inspect(checksum(first)+raw[size:])

    def test_checksum_extra_image_and_missing_scope_rejected(self):
        raw=scoped_snapshot();bad=bytearray(raw);bad[32]^=1
        missing=b.fixture_image({0:b.Property(0,b'x',None,1)})
        for value in (bytes(bad),raw+missing,missing+bytes(16)+missing):
            with self.assertRaises(ValueError):s.inspect(value)

    def test_scoped_data_reset_and_layout_changes_are_detected(self):
        raw=scoped_snapshot(reset=True);_,size=b.image_header(raw,0)
        before=s.inspect(raw)['positional_sha256']
        first=bytearray(raw[:size]);at=struct.unpack_from('<I',first,pointer(first,0x02cf0001))[0]&0xffffff
        for index in (at,at+4):
            changed=bytearray(first);changed[index]^=1
            self.assertNotEqual(before,s.inspect(checksum(changed)+raw[size:])['positional_sha256'])

    def test_existing_telemetry_exception_does_not_expand(self):
        def snapshot(value):
            ap={0x02cf0001:b.Property(0,b'x',None,1),
                b.c.devicesettings.SAVED_TELEMETRY:b.Property(0,value,None,len(value))}
            cp={k:b.Property(0,b'fixed',None,5) for k in b.c.devicesettings.PROTECTED}
            return b.fixture_image(ap)+bytes(16)+b.fixture_image(cp)
        self.assertEqual(s.inspect(snapshot(b'a'))['positional_sha256'],s.inspect(snapshot(b'b'))['positional_sha256'])
        self.assertNotEqual(s.inspect(snapshot(b'a'))['positional_sha256'],s.inspect(snapshot(b'ab'))['positional_sha256'])

    def test_projection_mode_is_explicit(self):
        raw=scoped_snapshot()
        for options in ({'readonly_scope':1},{'readonly_scope':True,'property_only':0}):
            with self.assertRaises(ValueError):b._parse_image(raw,**options)


if __name__=='__main__':unittest.main()
