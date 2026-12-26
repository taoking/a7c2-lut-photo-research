"""Read-only verification of a completed single-slot job's external close receipt.

The receipt attests to the job store and its terminal records. A trusted local
writer and private filesystem are assumed; this is not a digital signature.
"""
from contextlib import ExitStack
from dataclasses import dataclass
import fcntl
import hashlib
from itertools import islice
import os
from pathlib import Path

from .capturecamera import _Receipt
from .capturemac import _Key, NORMAL, SERVICE
from .captureevidence import _read_receipt
from .captureinspect import _json, _stamp
from .capturestore import DIR_FLAGS, Store, _parent, _private, encoded

SCHEMA = 'a7c2-single-slot-close/1'
READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def require_same_port(returned, service_key):
    """Compare physical locations across enumeration; USB addresses can change."""
    if (type(service_key) is not _Key or service_key.pid != SERVICE
            or type(returned) is not dict or set(returned) != {'pid', 'bus', 'ports', 'address'}
            or type(returned['ports']) is not list):
        raise ValueError('Normal return and current service port observations required')
    normal_key = _Key(returned['pid'], returned['bus'], tuple(returned['ports']), returned['address'])
    if normal_key.pid != NORMAL or normal_key.location != service_key.location:
        raise ValueError('Normal return and current service port locations differ')


@dataclass(frozen=True)
class ClosedJobFiles:
    directory: Path
    receipt: Path

    @property
    def delivery(self):
        return self.receipt.with_name(self.receipt.name + '.delivered')


def _read_at(parent, name, limit, stamps):
    fd = os.open(name, READ_FLAGS, dir_fd=parent)
    with os.fdopen(fd, 'rb') as stream:
        before = os.fstat(fd)
        _private(before)
        if not 0 < before.st_size <= limit:
            raise ValueError('Job record size outside limit')
        raw = stream.read(limit + 1)
        after = os.stat(name, dir_fd=parent, follow_symlinks=False)
        if len(raw) != before.st_size or _stamp(before) != _stamp(after) or _stamp(before) != _stamp(os.fstat(fd)):
            raise ValueError('Job record changed during inspection')
        stamps.append((parent, name, _stamp(before)))
        return raw


class CloseReceipt(_Receipt):
    """Reserve outside the job, before it runs. Publish only after confirmed close."""
    def __init__(self, path, store):
        if type(store) is not Store or store.close_attempted or store.seq:
            raise ValueError('Reserve against a fresh open job store')
        store.check()
        self.store = store
        root = os.fstat(store.fds[''])
        self.identity = [root.st_dev, root.st_ino]
        super().__init__(path, store.path)

    def publish(self, result):
        store = self.store
        if not store.close_confirmed or store.close_error_types or result.get('evidence_closed') is not True:
            raise ValueError('Confirmed job store closure required')
        disk_result = dict(result, evidence_closed=False)
        digest = hashlib.sha256(encoded(disk_result)).hexdigest()
        if digest != store.documents['exit.private.json']['sha256']:
            raise ValueError('Returned result differs from the recorded exit')
        receipt = {'schema': SCHEMA, 'root': self.identity, 'store_closed': True,
                   'body': store.documents['body.private.json']['sha256'], 'exit': digest,
                   'journal_length': store.seq, 'journal_head': store.head}
        _verify(store.path, receipt)
        self._save_raw(encoded(receipt))


def _verify(directory, seal):
    if seal.get('schema') != SCHEMA or seal.get('store_closed') is not True:
        raise ValueError('Independent job close receipt required')
    count = seal['journal_length']
    if type(count) is not int or not 1 <= count <= 2048:
        raise ValueError('Invalid job journal length')
    with ExitStack() as stack:
        def keep(fd):
            stack.callback(os.close, fd)
            return fd
        path, parent = _parent(directory)
        keep(parent)
        root = keep(os.open(path.name, DIR_FLAGS, dir_fd=parent))
        initial = os.fstat(root)
        _private(initial, True)
        if seal['root'] != [initial.st_dev, initial.st_ino]:
            raise ValueError('Receipt belongs to another job directory')
        lock = keep(os.open('session.lock', READ_FLAGS, dir_fd=root))
        lock_info = os.fstat(lock)
        _private(lock_info)
        if lock_info.st_size:
            raise ValueError('Invalid job lock')
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        records = {}
        stamps = []
        for name in ('body', 'exit'):
            raw = _read_at(root, name + '.private.json', 131072, stamps)
            if hashlib.sha256(raw).hexdigest() != seal[name]:
                raise ValueError('Receipt and job record differ')
            records[name] = _json(raw)
        events = keep(os.open('events', DIR_FLAGS, dir_fd=root))
        event_dir = os.fstat(events)
        _private(event_dir, True)
        with os.scandir(events) as entries:
            if sum(1 for _ in islice(entries, count + 1)) != count:
                raise ValueError('Incomplete or extended journal')
        head = '0' * 64
        for seq in range(count):
            raw = _read_at(events, f'{seq:08d}.json', 16384, stamps)
            event = _json(raw)
            if event['seq'] != seq or event['previous_sha256'] != head:
                raise ValueError('Broken job journal chain')
            head = hashlib.sha256(raw).hexdigest()
        for folder, name, stamp in stamps:
            if _stamp(os.stat(name, dir_fd=folder, follow_symlinks=False)) != stamp:
                raise ValueError('Previously read job record changed')
        if (head != seal['journal_head']
                or _stamp(initial) != _stamp(os.stat(path.name, dir_fd=parent, follow_symlinks=False))
                or _stamp(event_dir) != _stamp(os.stat('events', dir_fd=root, follow_symlinks=False))
                or _stamp(lock_info) != _stamp(os.stat('session.lock', dir_fd=root, follow_symlinks=False))):
            raise ValueError('Job directory or journal differs from receipt')
    body, result = records['body'], records['exit']
    exit_record = result.get('exit', {})
    flags = exit_record.get('facts', {})
    terminal = ('service_authenticated', 'service_stop_attempted', 'snapshot_validated',
                'service_stop_confirmed', 'normal_usb_reappeared')
    if (body.get('schema') != 'a7c2-single-slot-job/1' or body.get('body_checked') is not True
            or body.get('protocol_outcome_unknown') is not False or body.get('camera_exit_verified') is not False
            or body.get('evidence_closed') is not False or result.get('evidence_closed') is not False
            or any(flags.get(key) is not True for key in terminal)
            or result != dict(body, camera_exit_verified=True, exit=exit_record)):
        raise ValueError('Body and service exit evidence do not agree')
    return dict(result, evidence_closed=True)


def read_closed_job(directory, receipt):
    """Load the prior result from a separately closed receipt and its job."""
    if Path(directory).absolute() in Path(receipt).absolute().parents:
        raise ValueError('External job receipt required')
    return _verify(directory, _read_receipt(receipt))


def _simulation_delivery(seal):
    return {'schema': 'a7c2-single-slot-delivery/1', 'execution_kind': 'synthetic',
            'close_receipt_sha256': hashlib.sha256(encoded(seal)).hexdigest(),
            'private_lease_released': True, 'signal_handlers_restored': True}


def _read_delivery(files, *, execution_kind):
    """An inner close alone is inspectable but cannot authorize a follow-up."""
    if execution_kind != 'synthetic':
        raise ValueError('No native single-slot delivery format has been verified')
    if Path(files.directory).absolute() in Path(files.receipt).absolute().parents:
        raise ValueError('External job receipt required')
    seal = _read_receipt(files.receipt)
    delivery = _read_receipt(files.delivery)
    if encoded(delivery) != encoded(_simulation_delivery(seal)):
        raise ValueError('Outer cleanup record differs from the closed job receipt')
    result = _verify(files.directory, seal)
    if (_read_receipt(files.receipt) != seal or _read_receipt(files.delivery) != delivery):
        raise ValueError('Delivery changed during inspection')
    return result, delivery['close_receipt_sha256']


def read_delivered_job(files, *, execution_kind):
    """Reopen both layers and return the original completed job result."""
    return _read_delivery(files, execution_kind=execution_kind)[0]


def read_verification_pair(prior, verification, *, execution_kind):
    """Independently replay a receipt comparison, without opening a USB device."""
    from . import captureidentity, reloadstate

    before, digest = _read_delivery(prior, execution_kind=execution_kind)
    after = read_delivered_job(verification, execution_kind=execution_kind)
    state = {'install': 'target', 'restore': 'source', 'undo_before_program': 'source'}.get(before['route'])
    if (not state or after['route'] != 'verify_' + state or before['expected_after_boot'] != state
            or after.get('previous_close_sha256') != digest or before['binding'] != after['binding']
            or after.get('cold_start_reported_by_caller') is not True
            or after.get('boot_id_changed_and_AP_ranges_match') is not True
            or after.get('mutation_attempted') is not False
            or any(job.get('complete_files_settings_checked') is not True for job in (before, after))):
        raise ValueError('Verification does not belong to this completed job')
    captureidentity.require_match(before['identity'], after['identity'])
    def location(job):
        observed = job['exit']['observations']['returned_location']
        key = _Key(observed['pid'], observed['bus'], tuple(observed['ports']), observed['address'])
        if key.pid != NORMAL:
            raise ValueError('Normal USB return required')
        return key.location
    if location(before) != location(after):
        raise ValueError('Return locations differ')
    reloadstate.compare_after_boot(before['reload'], after['entry_boot'], expected_state=state)
    return {'execution_kind': execution_kind, 'prior_route': before['route'], 'route': after['route'],
            'receipt_pair_checked': True, 'physical_cold_start_confirmed': False,
            'camera_installation_complete': False, 'restore_verified': False}
