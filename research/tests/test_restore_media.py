import unittest
from unittest.mock import patch

from research import restore_media as media


class MediaTests(unittest.TestCase):
    def setUp(self):
        def apfs(store):
            return {'FilesystemType': 'apfs', 'APFSPhysicalStores': [{'APFSPhysicalStore': store}]}
        self.records = {
            'disk3s1': apfs('disk0s2'), 'disk3s5': apfs('disk0s2'), 'disk0s2': {'ParentWholeDisk': 'disk0'},
            'disk0': {'WholeDisk': True, 'VirtualOrPhysical': 'Unknown', 'BusProtocol': 'Apple Fabric'},
            'disk4s1': {'ParentWholeDisk': 'disk4', 'FilesystemType': 'hfs'},
            'disk4': {'WholeDisk': True, 'BusProtocol': 'USB'},
        }
        self.enterContext(patch.object(media.sys, 'platform', 'darwin'))
        self.enterContext(patch.object(media, '_volume', side_effect=lambda vol: vol))
        self.enterContext(patch.object(media, '_info', side_effect=self.records.__getitem__))

    def test_apfs_volumes_and_partitions_share_the_same_backing(self):
        with self.assertRaisesRegex(media.MediaUnverified, 'share'):
            media.sample(['disk3s5'], ['disk3s1'])
        self.records['disk4s2'] = {'ParentWholeDisk': 'disk4'}
        with self.assertRaisesRegex(media.MediaUnverified, 'share'):
            media.sample(['disk4s1'], ['disk4s2'])

    def test_distinct_whole_disks_and_stable_volume_sample(self):
        sample = media.sample(['disk3s1', 'disk3s5'], ['disk4s1'])
        self.assertEqual(sample[1][0][2], {'disk4'})
        self.records['disk4s1']['VolumeUUID'] = 'changed'
        self.assertNotEqual(sample, media.sample(['disk3s1', 'disk3s5'], ['disk4s1']))

    def test_fusion_overlap_or_split_copy(self):
        self.records['disk3s5']['APFSPhysicalStores'].append({'APFSPhysicalStore': 'disk4s1'})
        with self.assertRaisesRegex(media.MediaUnverified, 'share'):
            media.sample(['disk4s1'], ['disk3s5'])
        self.records['disk9'] = {'WholeDisk': True, 'BusProtocol': 'USB'}
        with self.assertRaisesRegex(media.MediaUnverified, 'span'):
            media.sample(['disk9'], ['disk3s1', 'disk4s1'])

    def test_disk_images_and_missing_apfs_members_are_unresolved(self):
        self.records['disk4']['BusProtocol'] = 'Disk Image'
        with self.assertRaisesRegex(media.MediaUnverified, 'resolved'):
            media.sample(['disk3s1'], ['disk4s1'])
        self.records['disk3s1'].pop('APFSPhysicalStores')
        with self.assertRaisesRegex(media.MediaUnverified, 'stores'):
            media.sample(['disk3s1'], ['disk4s1'])


class VolumeTests(unittest.TestCase):
    def test_snapshot_device_alias_needs_matching_mount_and_snapshot_evidence(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        import os
        import stat

        with TemporaryDirectory() as tmp:
            mount = Path(tmp).resolve()
            target = mount / 'receipt'
            target.touch()
            node = '/dev/disk91s1s1'
            real_stat = os.stat
            dev = real_stat(target).st_dev

            def stat_node(path, *args, **kwargs):
                if path == node:
                    return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=dev + 1)
                return real_stat(path, *args, **kwargs)

            record = {'APFSSnapshot': True, 'MountPoint': str(mount)}
            with patch.object(media.subprocess, 'check_output', return_value=f'header\n{node} 1\n'.encode()), \
                    patch.object(os, 'stat', side_effect=stat_node), patch.object(media, '_info', return_value=record):
                self.assertEqual(media._volume(target), 'disk91s1s1')
                record['MountPoint'] = str(mount / 'other')
                with self.assertRaises(media.MediaUnverified):
                    media._volume(target)
                record.update(MountPoint=str(mount), APFSSnapshot=False)
                with self.assertRaises(media.MediaUnverified):
                    media._volume(target)
