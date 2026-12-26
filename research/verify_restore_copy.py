"""Read back the Astia25% recovery copy using fingerprints retained outside the copy."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sys
import plistlib
import subprocess

from lutphoto import captureevidence, capturefullinspect, captureinspect, slotbundle
from research import restore_media


class CopyMismatch(ValueError):
    pass


def fingerprint(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def _match_inputs(inputs, files):
    core = captureinspect.CORE
    sources = {core[0]: inputs.ap, core[1]: inputs.cp}
    sources.update({'resources/' + name: raw for name, raw in inputs.resources.items()})
    for name, raw in sources.items():
        if fingerprint(raw) != files[name]:
            raise CopyMismatch('Bundle source differs from capture: ' + name)
    for role, raw, first, last in [('RAM', inputs.ram, core[2], core[4]),
                                   ('saved', inputs.saved, core[3], core[5])]:
        if fingerprint(raw) not in (files[first], files[last]):
            raise CopyMismatch('Bundle snapshot differs from both captured observations: ' + role)


def verify(archive, capture, receipt, bundle, receipt_sha256, manifest_sha256, review_sha256):
    for digest in (receipt_sha256, manifest_sha256, review_sha256):
        if not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest):
            raise CopyMismatch('Three independent SHA-256 fingerprints are required')
    accepted = captureevidence._read_receipt(receipt, expected_sha256=receipt_sha256)
    if accepted.get('phase') != 'CAPTURE_COMPLETE' or set(accepted.get('files', {})) != set(captureinspect.MATERIALS):
        raise CopyMismatch('Expected a complete 74-file capture receipt')

    # Keep the first inventory locked and recheck its stamps after opening the
    # bundle. The graph inspector independently reopens and hashes the copy.
    with closing(captureinspect._Reader(capture)) as guard:
        missing = set(captureinspect.MATERIALS) - guard.inventory
        if missing:
            raise CopyMismatch('Missing capture material: ' + ', '.join(sorted(missing)))
        checked = capturefullinspect.inspect(archive, capture, receipt, receipt_sha256=receipt_sha256)
        if checked['classification'] != 'CONSISTENT_SERVICE_CAPTURE_RECORDS':
            raise CopyMismatch('Capture inspection incomplete')
        with slotbundle._open_bundle(archive, bundle) as (_, inputs, target, binding):
            if binding['bundle_manifest_sha256'] != manifest_sha256 or binding['target_review_sha256'] != review_sha256:
                raise CopyMismatch('Bundle differs from the accepted manifest or target review')
            if target.report['selected_slot'] != 1 or target.report['name_utf8_sha256'] != hashlib.sha256(b'Astia25%').hexdigest():
                raise CopyMismatch('Expected Astia25% in slot 1')
            _match_inputs(inputs, accepted['files'])
        captureevidence._read_receipt(receipt, expected_sha256=receipt_sha256)
        guard.check()

    return {'classification': 'RECOVERY_COPY_CONTENTS_CHECKED', 'capture_materials': len(accepted['files']),
            'bundle_payloads': len(slotbundle.LIMITS), 'snapshot_observations': checked['snapshot_identities_reparsed'],
            'independent_medium_verified': False, 'camera_restore_verified': False}


def verify_from_originals(archive, capture, receipt, bundle, original_receipt, original_bundle, *, original_capture=None):
    if Path(original_receipt).samefile(receipt) or Path(original_bundle).samefile(bundle):
        raise CopyMismatch('Separate original and copy required')
    _, digest = captureevidence._read_receipt_with_digest(original_receipt)
    if original_capture is not None:
        checked = capturefullinspect.inspect(archive, original_capture, original_receipt, receipt_sha256=digest)
        if checked['classification'] != 'CONSISTENT_SERVICE_CAPTURE_RECORDS':
            raise CopyMismatch('Original capture inspection incomplete')
    with slotbundle._open_bundle(archive, original_bundle) as (_, _, _, binding):
        manifest = binding['bundle_manifest_sha256']
        review = binding['target_review_sha256']
    return verify(archive, capture, receipt, bundle, digest, manifest, review)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for field in ('archive', 'capture', 'receipt', 'bundle'):
        parser.add_argument('--' + field, required=True)
    for field in ('receipt-sha256', 'manifest-sha256', 'review-sha256', 'original-receipt', 'original-bundle'):
        parser.add_argument('--' + field)
    parser.add_argument('--check-media', action='store_true', help='Compare macOS backing disks before and after reading')
    parser.add_argument('--original-capture', help='Trusted original capture directory for the media comparison')
    args = parser.parse_args(argv)
    originals = (args.original_receipt, args.original_bundle)
    pins = (args.receipt_sha256, args.manifest_sha256, args.review_sha256)
    if not ((all(originals) and not any(pins)) or (all(pins) and not any(originals))):
        parser.error('Provide both original paths or all three independent digests')
    if bool(args.original_capture) != args.check_media or (args.check_media and not all(originals)):
        parser.error('Media comparison requires --check-media and all three original paths')
    try:
        common = (args.archive, args.capture, args.receipt, args.bundle)
        if args.check_media:
            locations = ((args.original_capture, *originals), common)
            before = restore_media.sample(*locations)
        if all(originals):
            result = verify_from_originals(*common, *originals, original_capture=args.original_capture)
        else:
            result = verify(*common, *pins)
        if args.check_media:
            if restore_media.sample(*locations) != before:
                raise CopyMismatch('Storage topology changed during readback')
            result['distinct_backing_disks_reported_by_macos'] = True
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError, plistlib.InvalidFileException) as error:
        # Only our own messages contain exclusively public, fixed inventory names.
        reason = str(error) if isinstance(error, (CopyMismatch, restore_media.MediaUnverified)) else type(error).__name__
        print(json.dumps({'classification': 'COPY_NOT_VERIFIED', 'reason': reason}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
