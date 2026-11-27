"""scripts/require_full_db_approval.sh 的两向验证。

这道闸的意义只有一条：**不设 ALLOW_FULL_DB=1 时，`make check-db` 必须在启动任何
pytest/连库之前就拒绝**。所以测试盯的是退出码与文案，而不是"跑没跑通"。

严格比较 `= "1"`：`ALLOW_FULL_DB=true` / `0` / 空 都不放行，避免"看着像真"的值放行全量。
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "require_full_db_approval.sh"
REPO_ROOT = SCRIPT.parents[1]


def _run(allow_value: str | None) -> "subprocess.CompletedProcess[str]":
    env = dict(os.environ)
    env.pop("ALLOW_FULL_DB", None)
    if allow_value is not None:
        env["ALLOW_FULL_DB"] = allow_value
    return subprocess.run(
        ["/bin/bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(REPO_ROOT),
    )


class FullDbGateRefusesByDefaultTest(unittest.TestCase):
    def test_unset_variable_refuses_with_guidance(self) -> None:
        result = _run(None)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("REFUSED", result.stderr)
        self.assertIn("ALLOW_FULL_DB=1", result.stderr)
        self.assertIn("2026-11-25", result.stderr)
        self.assertNotIn("DB_GATE", result.stdout)

    def test_zero_and_non_exact_values_do_not_unlock(self) -> None:
        for value in ("0", "true", "yes", "01", ""):
            with self.subTest(value=value):
                result = _run(value)
                self.assertEqual(result.returncode, 2, f"value={value!r}")
                self.assertIn("REFUSED", result.stderr)


class FullDbGateAllowsExplicitOptInTest(unittest.TestCase):
    def test_exact_one_unlocks(self) -> None:
        result = _run("1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DB_GATE", result.stdout)
        self.assertIn("ALLOW_FULL_DB=1", result.stdout)
        self.assertEqual(result.stderr, "")


class FullDbGateIsWiredIntoCheckDbTest(unittest.TestCase):
    def test_makefile_runs_gate_before_the_body(self) -> None:
        """按 Makefile 文本断言顺序：守卫 → 放行闸 → 全量 recipe。

        不执行 make（那会真有跑起来的风险）：只读文件，确认闸的行号在全量那行之前。
        """
        makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
        lines = makefile.splitlines()
        start = next(i for i, l in enumerate(lines) if l.startswith("check-db:"))
        block = []
        for line in lines[start + 1:]:
            if line and not line.startswith("\t"):
                break
            block.append(line)
        gate_at = next(
            i for i, l in enumerate(block) if "require_full_db_approval.sh" in l
        )
        body_at = next(i for i, l in enumerate(block) if "alembic upgrade head" in l)
        self.assertLess(gate_at, body_at)
        self.assertIn("check_toolchain.sh", block[0])


if __name__ == "__main__":
    unittest.main()
