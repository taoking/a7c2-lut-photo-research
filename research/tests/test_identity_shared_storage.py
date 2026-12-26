"""Only synthetic shared read ranges; general settings must remain strict."""
import struct
import unittest
from unittest.mock import patch
from lutphoto import bk4 as b,captureidentity as i
from research.tests.test_captureidentity import SERIAL


def checksum(raw):
    raw=bytearray(raw);struct.pack_into('<I',raw,32,sum(raw[:32])+sum(raw[36:]));return bytes(raw)


def shared_image(*,serial=True,partial=True):
    props={0:b.Property(0,b'ABCD',None,4),1:b.Property(0,b'EFGH',None,4)}
    if serial:props[i.SERIAL_PROPERTY]=b.Property(0,SERIAL,None,4)
    raw=bytearray(b.fixture_image(props));h,_=b.image_header(raw,0)
    table=b.HEADER.size+h[4]*b.ENTRY.size
    pointer=struct.unpack_from('<I',raw,table+2)[0]
    struct.pack_into('<I',raw,table+b.ENTRY.size+2,pointer+(1 if partial else 0))
    return checksum(raw)


def snapshot(first=None,second=None):
    return (shared_image() if first is None else first)+bytes(16)+(shared_image(serial=False) if second is None else second)


class SharedIdentityTests(unittest.TestCase):
    def test_exact_and_partial_shared_reads_extract_same_identity_but_settings_reject(self):
        for partial in (False,True):
            raw=snapshot(shared_image(partial=partial));value=i.from_snapshot(raw,model=i.MODEL)
            self.assertEqual(value,i.from_snapshot(snapshot(),model=i.MODEL))
            with self.assertRaises(ValueError):b.parse_snapshot(raw)
            with self.assertRaises(ValueError):b.parse_image(raw)

    def test_only_selected_property_is_materialized(self):
        raw=snapshot();calls=[];original=b.Property
        def record(attr,data,reset,maximum):
            calls.append(len(data));return original(attr,data,reset,maximum)
        with patch.object(b,'Property',side_effect=record):serial=b._snapshot_property(raw,i.SERIAL_PROPERTY)
        self.assertEqual(serial.data,SERIAL);self.assertEqual(calls,[4])

    def test_other_property_extent_is_still_validated_before_identity(self):
        raw=bytearray(shared_image());h,_=b.image_header(raw,0);table=b.HEADER.size+h[4]*b.ENTRY.size
        struct.pack_into('<I',raw,table+2,0x01ffffff)
        with self.assertRaises(ValueError):i.from_snapshot(snapshot(checksum(raw)),model=i.MODEL)

    def test_subsystem_row_alias_stays_rejected(self):
        raw=bytearray(shared_image());struct.pack_into('<HI',raw,b.HEADER.size+b.ENTRY.size,1,0)
        with self.assertRaises(ValueError):i.from_snapshot(snapshot(checksum(raw)),model=i.MODEL)

    def test_checksum_ambiguity_truncation_and_scan_budget_stay_rejected(self):
        first=shared_image();second=shared_image(serial=False);bad=bytearray(second);bad[32]^=1
        for raw in (snapshot(first,bytes(bad)),snapshot()[:-1],snapshot()+first,first):
            with self.assertRaises(ValueError):i.from_snapshot(raw,model=i.MODEL)
        with patch.object(b,'MAX_SCAN_WORK',len(first)):
            with self.assertRaises(ValueError):i.from_snapshot(snapshot(),model=i.MODEL)

    def test_no_second_image_identity_fallback_or_property_id_coercion(self):
        with self.assertRaises(ValueError):i.from_snapshot(snapshot(shared_image(serial=False),shared_image()),model=i.MODEL)
        for key in (True,-1,0xffffffff,'00e70003'):
            with self.assertRaises(ValueError):b._snapshot_property(snapshot(),key)


if __name__=='__main__':unittest.main()
