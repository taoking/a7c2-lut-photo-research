"""Post-close evidence checks, with ordinary private files and synthetic sessions."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lutphoto import jobreceipt, jobrun
from research.tests.job_sdk_fixture import Session


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.job = base / 'job'
        self.path = base / 'receipt.json'
        self.session = Session(self.job, simulate_auth=True)
        self.addCleanup(self.session.close)
        self.receipt = jobreceipt.CloseReceipt(self.path, self.session.store)
        self.addCleanup(self.receipt.close)

    def finish(self):
        result = self.session.execute()
        jobrun._exit(self.session.port, self.session.store, result)
        self.receipt.publish(result)
        self.receipt.close()
        return result

    def test_independent_process_recovers_exact_closed_result(self):
        result = self.finish()
        code = ('from lutphoto.jobreceipt import read_closed_job; import json,sys; '
                'print(json.dumps(read_closed_job(*sys.argv[1:])))')
        output = subprocess.check_output([sys.executable, '-B', '-c', code, self.job, self.path])
        self.assertEqual(json.loads(output), result)

    def test_failed_close_never_delivers_a_valid_receipt(self):
        result = self.session.execute()
        with patch.object(self.session.store, 'close', side_effect=OSError('close failed')):
            with self.assertRaises(OSError):
                jobrun._exit(self.session.port, self.session.store, result)
        with self.assertRaises(ValueError):
            self.receipt.publish(dict(result, evidence_closed=True))
        self.receipt.close()
        self.assertEqual(self.path.read_bytes(), b'')
        with self.assertRaises(ValueError):
            jobreceipt.read_closed_job(self.job, self.path)

    def test_tampered_records_missing_events_and_substituted_directory_rejected(self):
        self.finish()
        event = self.job / 'events/00000001.json'
        for path in (event, self.job / 'exit.private.json', self.job / 'body.private.json'):
            original = path.read_bytes()
            path.write_bytes(original + b' ')
            with self.assertRaises(ValueError):
                jobreceipt.read_closed_job(self.job, self.path)
            path.write_bytes(original)
        event.unlink()
        with self.assertRaises(ValueError):
            jobreceipt.read_closed_job(self.job, self.path)
        with Session(self.job.parent / 'other') as other:
            with self.assertRaises(ValueError):
                jobreceipt.read_closed_job(other.store.path, self.path)

    def test_failed_second_synthetic_handshake_precedes_all_job_requests(self):
        from lutphoto.captureauth import SyntheticDriver
        from research.tests import test_captureauth
        actual_tape = test_captureauth.tape
        def failed_tape(pid):
            if pid == 0x0336:
                return SyntheticDriver(pid, [('control', 0), ('write', 516),
                                             ('read', TimeoutError('synthetic service reply lost'))])
            return actual_tape(pid)
        with patch.object(test_captureauth, 'tape', side_effect=failed_tape), patch.object(jobrun, '_execute') as body:
            with self.assertRaises(TimeoutError):
                Session(self.job.parent / 'failed-auth', simulate_auth=True)
        body.assert_not_called()
        self.assertFalse((self.job.parent / 'failed-auth').exists())

    def test_preclose_record_or_changed_return_value_rejected(self):
        result = self.session.execute()
        jobrun._exit(self.session.port, self.session.store, result)
        with self.assertRaises(ValueError):
            self.receipt.publish(dict(result, route='restore'))
        with self.assertRaises(ValueError):
            jobreceipt.read_closed_job(self.job, self.job / 'exit.private.json')
        self.assertEqual(self.path.read_bytes(), b'')
