"""F11.01-A acceptance helper unit tests."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = (
    Path(__file__).resolve().parents[1] / "f11_01a_acceptance_common.py"
)
SPEC = importlib.util.spec_from_file_location("f11_common", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
f11_common = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(f11_common)


class F11AcceptanceCommonTests(unittest.TestCase):
    def test_validate_test_database_accepts_only_isolated_schema(self):
        self.assertEqual(
            f11_common.require_isolated_test_database(
                "mysql+pymysql://root:root@127.0.0.1:3306/"
                "wa_f1101a_acceptance_test"
            ),
            "wa_f1101a_acceptance_test",
        )
        with self.assertRaisesRegex(SystemExit, "isolated _test"):
            f11_common.require_isolated_test_database(
                "mysql+pymysql://root:root@127.0.0.1:3306/whatsapp"
            )

    def test_expected_counts_separate_suppressed_missing_and_eligible(self):
        contacts = [
            {
                "id": "a",
                "suppressed": True,
                "marketing_consent": True,
                "variables": {"first_name": "Alice"},
            },
            {"id": "b", "suppressed": False, "marketing_consent": True, "variables": {}},
            {
                "id": "c",
                "suppressed": False,
                "marketing_consent": True,
                "variables": {"first_name": "Carol"},
            },
            {"id": "d", "suppressed": False, "marketing_consent": False, "variables": {}},
        ]
        variable_keys = ["first_name"]
        fallbacks = {"first_name": None}

        result = f11_common.expected_counts(contacts, variable_keys, fallbacks)

        self.assertEqual(
            result,
            {
                "eligible": 1,
                "suppressed": 1,
                "errors": 2,
                "missing_variable_contacts": {"b"},
                "missing_consent_contacts": {"d"},
            },
        )

    def test_explicit_fallback_removes_missing_variable_error(self):
        contacts = [
            {
                "id": "b",
                "suppressed": False,
                "marketing_consent": True,
                "variables": {},
            },
        ]
        result = f11_common.expected_counts(
            contacts,
            ["first_name"],
            {"first_name": "customer"},
        )
        self.assertEqual(
            result,
            {
                "eligible": 1,
                "suppressed": 0,
                "errors": 0,
                "missing_variable_contacts": set(),
                "missing_consent_contacts": set(),
            },
        )

    def test_result_contract_accepts_only_required_shape(self):
        valid = {
            "id": "00000000-0000-4000-8000-000000000001",
            "campaign_id": "00000000-0000-4000-8000-000000000002",
            "campaign_version": 1,
            "config_hash": "a" * 64,
            "validation_token": "token",
            "expires_at": "2026-11-03T12:00:00.000000Z",
            "eligible_count": 1,
            "suppressed_count": 0,
            "errors": [],
        }

        self.assertIsNone(f11_common.validate_result_contract(valid))
        with self.assertRaises(AssertionError):
            f11_common.validate_result_contract({"id": "x"})

    def test_artifact_sha256_is_content_stable(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "evidence.json"
            artifact.write_bytes(b'{"status":"ok"}\n')
            first = f11_common.artifact_sha256(artifact)
            second = f11_common.artifact_sha256(artifact)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)
