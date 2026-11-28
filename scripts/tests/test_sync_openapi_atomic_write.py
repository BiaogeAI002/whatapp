"""Regression tests for replacing the handwritten OpenAPI document on disk."""

import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import sync_openapi_doc_coverage as sync


class AtomicWriteTests(unittest.TestCase):
    def test_replace_failure_preserves_original_and_removes_temporary_file(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "openapi.json"
            original = b'{"old": true}\r\n'
            replacement = b'{"new": true}\n'
            target.write_bytes(original)
            failure = OSError("simulated replace failure")

            def fail_replace(src, dst):
                staged = Path(src)
                self.assertEqual(Path(dst), target)
                self.assertEqual(staged.parent, target.parent)
                self.assertNotEqual(staged, target)
                self.assertEqual(staged.read_bytes(), replacement)
                self.assertEqual(target.read_bytes(), original)
                raise failure

            with patch.object(sync.os, "replace", side_effect=fail_replace) as replace:
                with self.assertRaises(OSError) as raised:
                    sync._atomic_write(target, replacement)

            replace.assert_called_once()
            self.assertIs(raised.exception, failure)
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(list(target.parent.iterdir()), [target])

    def test_success_updates_bytes_and_preserves_exact_permission_bits(self):
        with TemporaryDirectory() as directory:
            target = Path(directory) / "openapi.json"
            target.write_bytes(b"{}\n")
            target.chmod(0o641)
            replacement = b'{"updated": true}\n'

            sync._atomic_write(target, replacement)

            self.assertEqual(target.read_bytes(), replacement)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o641)
            self.assertEqual(list(target.parent.iterdir()), [target])
