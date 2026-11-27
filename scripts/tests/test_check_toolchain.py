"""scripts/check_toolchain.sh 的两向验证。

这个脚本存在的唯一理由，是把「缺工具导致的 127」与「真的代码红」分开，
所以测试必须同时覆盖两向：
  - 工具缺失 → EXIT=2，且 stderr 有可 grep 的 `ENV: <tool> 不在 PATH`；
  - 工具齐   → EXIT=0，且不再出现「不在 PATH」。
第二向用临时目录里造出来的同名可执行文件，不依赖本机真实 uv/pnpm 装在何处。
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "check_toolchain.sh"
REPO_ROOT = SCRIPT.parents[1]


def _run(script: Path, path_value: str) -> "subprocess.CompletedProcess[str]":
    env = {"PATH": path_value, "HOME": os.environ.get("HOME", "/root")}
    return subprocess.run(
        ["/bin/bash", str(script)],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(REPO_ROOT),
    )


class CheckToolchainMissingTest(unittest.TestCase):
    def test_missing_tools_exit_2_and_name_them(self) -> None:
        with tempfile.TemporaryDirectory() as empty:
            result = _run(SCRIPT, empty)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("ENV: uv 不在 PATH", result.stderr)
        self.assertIn("ENV: pnpm 不在 PATH", result.stderr)
        self.assertIn("EXIT=2", result.stderr)

    def test_only_one_tool_missing_counts_as_missing(self) -> None:
        with tempfile.TemporaryDirectory() as bindir:
            stub = Path(bindir) / "uv"
            stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            stub.chmod(0o755)
            result = _run(SCRIPT, bindir)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("ENV: pnpm 不在 PATH", result.stderr)
        self.assertNotIn("ENV: uv 不在 PATH", result.stderr)
        self.assertIn("缺 1 项工具", result.stderr)


    def test_non_executable_tools_exit_2(self) -> None:
        """在 PATH 里但 chmod 644：`command -v` 仍返回 0，必须靠 -x 抓住（否则真跑 126）。

        这是 2026-11-28 测试QA 打出来的假绿：只判名字可解析时脚本 exit 0，
        后面真调 `uv --version` 是 Permission denied / 126，与"代码红"又混成一团。
        """
        with tempfile.TemporaryDirectory() as bindir:
            for name in ("uv", "pnpm"):
                stub = Path(bindir) / name
                stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                stub.chmod(0o644)
            result = _run(SCRIPT, bindir)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("ENV: uv 在 PATH 但不是可执行文件", result.stderr)
        self.assertIn("ENV: pnpm 在 PATH 但不是可执行文件", result.stderr)
        self.assertNotIn("不在 PATH", result.stderr)
        self.assertIn("缺 2 项工具", result.stderr)


class CheckToolchainPresentTest(unittest.TestCase):
    def test_both_tools_present_exit_0(self) -> None:
        with tempfile.TemporaryDirectory() as bindir:
            for name in ("uv", "pnpm"):
                stub = Path(bindir) / name
                stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                stub.chmod(0o755)
            result = _run(SCRIPT, bindir)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ENV: uv=", result.stdout)
        self.assertIn("pnpm=", result.stdout)
        self.assertNotIn("不在 PATH", result.stderr)


if __name__ == "__main__":
    unittest.main()
