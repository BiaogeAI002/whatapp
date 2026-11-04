"""F21 Wave-2 combined acceptance helper tests."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = (
    Path(__file__).resolve().parents[1] / "f21_wave2_acceptance_common.py"
)
SPEC = importlib.util.spec_from_file_location("wave2_common", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
wave2_common = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wave2_common)


class F21Wave2AcceptanceCommonTests(unittest.TestCase):
    def test_validate_test_database_accepts_only_isolated_schema(self):
        self.assertEqual(
            wave2_common.require_isolated_test_database(
                "mysql+pymysql://root:root@127.0.0.1:3306/"
                "wa_wave2_acceptance_test"
            ),
            "wa_wave2_acceptance_test",
        )
        with self.assertRaisesRegex(SystemExit, "isolated _test"):
            wave2_common.require_isolated_test_database(
                "mysql+pymysql://root:root@127.0.0.1:3306/whatsapp"
            )

    def test_artifact_sha256_is_content_stable(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "evidence.json"
            artifact.write_bytes(b'{"status":"ok"}\n')
            first = wave2_common.artifact_sha256(artifact)
            second = wave2_common.artifact_sha256(artifact)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)
        self.assertEqual(
            first,
            "6489d6d7a33c5d40e18fc61eeb6c34c341279ee61816394dde5189aa4ad8fae5",
        )

    def test_python_script_command_uses_current_interpreter_and_explicit_args(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script = root / "seed.py"
            output = root / "seed.json"
            command = wave2_common.python_script_command(
                script,
                "--output",
                output,
            )
        self.assertEqual(command[1], str(script))
        self.assertEqual(command[2:], ["--output", str(output)])
