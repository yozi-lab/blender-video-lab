"""Partial transfers and Windows metadata contention."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bvl import storage


class StorageTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.source = self.folder / 'source'
        self.source.write_bytes(b'input')
        self.sha = storage.digest(self.source)
        self.dest = self.folder / 'dest'

    def test_size_limit_is_inclusive_even_on_retry(self):
        with self.assertRaises(ValueError):
            storage.copy_checked(self.source, self.dest, self.sha, max_bytes=4)
        self.assertEqual(list(self.folder.iterdir()), [self.source])
        storage.copy_checked(self.source, self.dest, self.sha, max_bytes=5)
        self.assertEqual(self.dest.read_bytes(), b'input')
        with self.assertRaises(ValueError):
            storage.copy_checked(self.source, self.dest, self.sha, max_bytes=4)

    def test_cleanup_only_our_failed_copy(self):
        other = self.folder / '.copy-existing'
        other.write_bytes(b'keep')
        with self.assertRaises(ValueError):
            storage.copy_checked(self.source, self.dest, 'wrong')
        with patch.object(storage.secrets, 'token_hex', return_value='existing'):
            with self.assertRaises(FileExistsError):
                storage.copy_checked(self.source, self.dest, self.sha)
        self.assertEqual(set(self.folder.iterdir()), {self.source, other})
        self.assertEqual(other.read_bytes(), b'keep')

    def test_existing_destination_survives(self):
        self.dest.write_bytes(b'keep')
        with self.assertRaises(ValueError):
            storage.copy_checked(self.source, self.dest, self.sha)
        self.assertEqual(self.dest.read_bytes(), b'keep')

    @patch('sys.platform', 'win32')
    @patch('time.sleep')
    def test_transient_windows_sharing_error_retried(self, sleep):
        original = Path.replace
        attempts = []

        def busy_once(path, dest):
            attempts.append(path)
            if len(attempts) == 1:
                raise PermissionError()
            return original(path, dest)

        with patch.object(Path, 'replace', busy_once):
            storage.write_json(self.dest, {'state': 'done'})
        self.assertEqual(storage.read_json(self.dest), {'state': 'done'})
        self.assertEqual(len(attempts), 2)
        sleep.assert_called_once()

    @patch('sys.platform', 'win32')
    @patch('time.sleep')
    def test_permanent_windows_error_keeps_old_state_and_cleans_temp(self, sleep):
        self.dest.write_bytes(b'previous')
        with patch.object(Path, 'replace', side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                storage.write_json(self.dest, {'state': 'new'})
        self.assertEqual(self.dest.read_bytes(), b'previous')
        self.assertFalse(list(self.folder.glob('.write-*')))
        self.assertLessEqual(sleep.call_count, 5)
