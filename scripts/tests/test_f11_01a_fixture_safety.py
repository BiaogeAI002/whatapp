"""Synthetic-only tests for acceptance handoff and evidence (no browser/database)."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

SCRIPTS = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "common", SCRIPTS / "f11_01a_acceptance_common.py"
)
assert spec and spec.loader
common = importlib.util.module_from_spec(spec)
spec.loader.exec_module(common)


class FixtureSafetyTests(unittest.TestCase):
    def setUp(self):
        self.seed = {
            key: {"tenant_id": str(uuid4())} for key in ("primary", "isolated")
        }

    def test_db_guard_before_parsing(self):
        for url in (None, "", "  "):
            with (
                patch.object(common, "urlsplit", side_effect=AssertionError),
                self.assertRaisesRegex(SystemExit, "DATABASE_URL"),
            ):
                common.require_isolated_test_database(url)

    def test_tenant_pair_rejects_missing_empty_malformed_and_same_id(self):
        self.assertEqual(
            common.tenant_pair(self.seed),
            tuple(x["tenant_id"] for x in self.seed.values()),
        )
        for value in (
            {},
            {"tenant_id": ""},
            {"tenant_id": "bad"},
            self.seed["primary"],
        ):
            with self.assertRaisesRegex(ValueError, "tenant"):
                common.tenant_pair({**self.seed, "isolated": value})

    def test_private_reusable_handoff_expiry_and_explicit_cleanup(self):
        with tempfile.TemporaryDirectory() as root:
            with patch("time.time", return_value=100):
                path = common.save_seed(self.seed, Path(root))
                second = common.save_seed(self.seed, Path(root))
                self.assertNotEqual(path.parent, second.parent)
                self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                for _ in range(2):
                    self.assertEqual(common.load_seed(path), self.seed)
            with (
                patch("time.time", return_value=100 + common.SEED_TTL),
                self.assertRaisesRegex(ValueError, "expired"),
            ):
                common.load_seed(path)
            self.assertFalse(path.exists())
            common.remove_seed(second)
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_separate_consumer_process_does_not_destroy_handoff(self):
        with tempfile.TemporaryDirectory() as root:
            path = common.save_seed(self.seed, Path(root))
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        "from pathlib import Path; import sys; "
                        "from f11_01a_acceptance_common import load_seed; load_seed(Path(sys.argv[1]))"
                    ),
                    str(path),
                ],
                cwd=SCRIPTS,
                check=True,
                capture_output=True,
            )
            self.assertEqual(result.stdout, b"")
            self.assertEqual(common.load_seed(path), self.seed)
            common.remove_seed(path)

    def test_cleanup_rejects_foreign_paths_links_and_nonprivate_files(self):
        with tempfile.TemporaryDirectory() as root:
            path = common.save_seed(self.seed, Path(root))
            foreign = Path(root) / "keep"
            foreign.write_text("keep")
            with self.assertRaises(ValueError):
                common.remove_seed(foreign)
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                common.load_seed(path)
            path.unlink()
            path.symlink_to(foreign)
            with self.assertRaises(ValueError):
                common.remove_seed(path)
            self.assertEqual(foreign.read_text(), "keep")

    def test_object_isolation_requires_positive_control_and_foreign_absence(self):
        common.require_object_isolation(1, 0)
        for counts in ((0, 0), (1, 1), (0, 1)):
            with self.assertRaises(AssertionError):
                common.require_object_isolation(*counts)

    def test_validation_evidence_uses_field_and_value_allowlists(self):
        result = {
            "eligible_count": 1,
            "suppressed_count": 2,
            "validation_token": "SECRET",
            "unknown": "SECRET",
            "errors": [
                {"code": "VARIABLE_MISSING", "contact_id": "SECRET"},
                {"code": "SECRET"},
            ],
        }
        evidence = common.validation_evidence(result)
        self.assertEqual(
            evidence,
            {
                "eligible_count": 1,
                "suppressed_count": 2,
                "error_codes": ["VARIABLE_MISSING", "OTHER"],
            },
        )
        self.assertNotIn("SECRET", json.dumps(evidence))
