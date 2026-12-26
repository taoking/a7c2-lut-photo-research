"""Cross-process inspection of the offline single-slot delivery boundary."""
from contextlib import ExitStack, contextmanager
import fcntl
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lutphoto import jobreceipt, jobrun
from lutphoto.capturecontrol import OperationCancelled
from research.tests import job_sdk_fixture as fixture


READ = """
import sys
from pathlib import Path
from lutphoto.jobreceipt import ClosedJobFiles, read_delivered_job
job = Path(sys.argv[1])
try:
    result = read_delivered_job(ClosedJobFiles(job, job.with_suffix('.close.json')), execution_kind='synthetic')
except (ValueError, OSError):
    sys.exit(2)
sys.exit(0 if result['evidence_closed'] else 1)
"""


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.job = self.root / 'job'
        self.files = jobreceipt.ClosedJobFiles(self.job, self.job.with_suffix('.close.json'))

    def reader(self, expected):
        proc = subprocess.run([sys.executable, '-B', '-c', READ, self.job], capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, expected, proc.stderr.decode())

    def body(self, session):
        jobrun._exit(session.port, session.store, session.execute())

    def test_real_lease_contends_and_delivery_waits_for_signal_restoration(self):
        original = fixture.SignalCancellation._restore
        def inspect_restore(scope, **options):
            self.assertTrue(jobreceipt.read_closed_job(self.job, self.files.receipt)['evidence_closed'])
            self.reader(2)
            with (self.root / 'simulation.lock').open('rb') as free:
                fcntl.flock(free, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return original(scope, **options)
        previous = [signal.getsignal(n) for n in (signal.SIGINT, signal.SIGTERM)]
        with patch.object(fixture.SignalCancellation, '_restore', inspect_restore):
            with fixture.delivered_session(self.job) as session:
                contender = """
from pathlib import Path
import sys
from research.tests.job_sdk_fixture import delivered_session
try:
    with delivered_session(Path(sys.argv[1])):
        sys.exit(1)
except BlockingIOError:
    sys.exit(2)
"""
                other = self.root / 'other'
                code = subprocess.run([sys.executable, '-B', '-c', contender, other], timeout=10).returncode
                self.assertEqual(code, 2)
                self.assertFalse(other.exists())
                self.body(session)
        self.assertEqual(previous, [signal.getsignal(n) for n in (signal.SIGINT, signal.SIGTERM)])
        self.reader(0)
        with self.assertRaises(ValueError):
            jobreceipt.read_delivered_job(self.files, execution_kind='native')

    def test_lost_unlock_or_restore_confirmation_blocks_independent_reader(self):
        real_lease = fixture._simulation_lease
        real_restore = fixture.SignalCancellation._restore
        @contextmanager
        def failed_unlock(directory):
            with real_lease(directory):
                yield
            raise OSError('lost unlock confirmation')
        def failed_restore(scope, **options):
            real_restore(scope, **options)
            raise OSError('lost restoration confirmation')
        for point, injection in (('unlock', patch.object(fixture, '_simulation_lease', failed_unlock)),
                                 ('restore', patch.object(fixture.SignalCancellation, '_restore', failed_restore))):
            self.job = self.root / point
            with self.subTest(point=point), injection:
                with self.assertRaises(OSError):
                    with fixture.delivered_session(self.job) as session:
                        self.body(session)
                self.reader(2)
                self.assertTrue(jobreceipt.read_closed_job(self.job, self.job.with_suffix('.close.json'))['evidence_closed'])

    def test_actual_cancellation_prevents_delivery(self):
        with self.assertRaises(OperationCancelled):
            with fixture.delivered_session(self.job) as session:
                self.body(session)
                signal.raise_signal(signal.SIGTERM)
        self.assertTrue((self.job / 'exit.private.json').exists())
        self.reader(2)

    def test_failed_inner_close_or_failed_publication_cannot_deliver(self):
        real_close = jobreceipt.CloseReceipt.close
        def lost_close(receipt):
            real_close(receipt)
            raise OSError('close confirmation lost')
        for point, injection in (('close', patch.object(jobreceipt.CloseReceipt, 'close', lost_close)),
                                 ('publish', patch('lutphoto.io.os.link', side_effect=OSError('link failed')))):
            self.job = self.root / point
            with self.subTest(point=point), ExitStack() as faults, self.assertRaises(OSError):
                with fixture.delivered_session(self.job) as session:
                    self.body(session)
                    # Only affect final receipt delivery, after the simulated job has exited.
                    faults.enter_context(injection)
            self.reader(2)
            self.assertTrue((self.job / 'exit.private.json').exists())

    def test_process_exit_after_link_leaves_an_unusable_delivery(self):
        child = """
import os, sys
from pathlib import Path
from unittest.mock import patch
from research.tests.job_sdk_fixture import delivered_session
from lutphoto import jobrun
job = Path(sys.argv[1])
with delivered_session(job) as session:
    jobrun._exit(session.port, session.store, session.execute())
    # The pending and delivery names are now both visible when unlink is called.
    def interrupt(path):
        assert path.name.endswith('.delivered.pending') and path.stat().st_nlink == 2
        os._exit(86)
    patch.object(Path, 'unlink', interrupt).start()
"""
        proc = subprocess.run([sys.executable, '-B', '-c', child, self.job], capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 86, proc.stderr.decode())
        self.assertEqual(self.files.delivery.stat().st_nlink, 2)
        self.reader(2)

    def test_mixed_or_altered_delivery_rejected_before_next_request(self):
        with fixture.delivered_session(self.job) as session:
            self.body(session)
        other = self.root / 'other-job'
        with fixture.delivered_session(other, 'restore') as session:
            self.body(session)
        other_files = jobreceipt.ClosedJobFiles(other, other.with_suffix('.close.json'))
        for label in ('mixed', 'changed', 'missing'):
            if label == 'mixed':
                self.files.delivery.write_bytes(other_files.delivery.read_bytes())
            elif label == 'changed':
                seal = json.loads(self.files.delivery.read_bytes())
                seal['close_receipt_sha256'] = '0' * 64
                self.files.delivery.write_text(json.dumps(seal))
            else:
                self.files.delivery.unlink()
            self.reader(2)
            with fixture.Session(self.root / label, 'verify_target') as verify:
                with self.assertRaises(jobrun.JobStopped):
                    verify.execute(previous=self.files, cold_start_confirmed=True)
                self.assertFalse(verify.packets)

    def test_same_configuration_from_another_job_cannot_replace_verified_receipt(self):
        for name in ('first', 'second'):
            with fixture.delivered_session(self.root / name) as session:
                self.body(session)
        def files(name):
            directory = self.root / name
            return jobreceipt.ClosedJobFiles(directory, directory.with_suffix('.close.json'))
        with fixture.delivered_session(self.root / 'check', 'verify_target', image_mode=0) as session:
            session.boot_id = b'99999999-2222-3333-4444-555555555555\n'
            result = session.execute(previous=files('first'), cold_start_confirmed=True)
            jobrun._exit(session.port, session.store, result)
        code = """
from pathlib import Path
import sys
from lutphoto.jobreceipt import ClosedJobFiles, read_verification_pair
def files(path):
    return ClosedJobFiles(path, path.with_suffix('.close.json'))
first, second = map(Path, sys.argv[1:])
result = read_verification_pair(files(first), files(second), execution_kind='synthetic')
assert result['receipt_pair_checked'] and not result['physical_cold_start_confirmed']
"""
        subprocess.run([sys.executable, '-B', '-c', code, self.root / 'first', self.root / 'check'],
                       timeout=20, check=True)
        for name, kind in (('second', 'synthetic'), ('first', 'native')):
            with self.subTest(name=name, kind=kind), self.assertRaises(ValueError):
                jobreceipt.read_verification_pair(files(name), files('check'), execution_kind=kind)

    def test_delivery_removed_during_journal_read_cannot_certify_success(self):
        with fixture.delivered_session(self.job) as session:
            self.body(session)
        verify = jobreceipt._verify
        def remove(*args):
            result = verify(*args)
            self.files.delivery.unlink()
            return result
        with patch.object(jobreceipt, '_verify', remove), self.assertRaises(FileNotFoundError):
            jobreceipt.read_delivered_job(self.files, execution_kind='synthetic')
