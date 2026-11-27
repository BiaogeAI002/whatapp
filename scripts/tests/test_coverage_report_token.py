"""§251：check-db 的覆盖率报告每次必须唯一，校验读到的必须就是本次写的那一份。

固定路径的假绿已实测：机器上留着 2026-11-25 15:45 的 `Service/coverage.json`，
pytest 这次什么都没产出，`check_coverage.py` 照样 RC=0 ——「通过」未必是本次结果。
所以这条链要同时满足三件事：报告名带令牌、写的路径 == 校验的路径、读到不存在就失败（不退回旧文件）。

这里只做静态/dry-run 与 CLI 级验证，不跑 check-db、不建库。
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MAKEFILE = REPO_ROOT / "Makefile"
CHECK = REPO_ROOT / "Service" / "scripts" / "check_coverage.py"

PASSING = {
    "covered_lines": 90,
    "num_statements": 100,
    "covered_branches": 18,
    "num_branches": 20,
}
LOW = {
    "covered_lines": 50,
    "num_statements": 100,
    "covered_branches": 10,
    "num_branches": 20,
}
STALE_MTIME = 1764056713.0  # 2026-11-25 15:45:13 +08:00，实测那份旧产物的 mtime


def _write(path: Path, totals: dict[str, int]) -> Path:
    path.write_text(json.dumps({"totals": totals}), encoding="utf-8")
    return path


def _check(report: Path) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(
        [sys.executable, str(CHECK), str(report)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )


def _dry_run(target: str) -> "subprocess.CompletedProcess[str]":
    """`make -n` 只打印 recipe、不执行，所以不会真拉起全量。"""
    return subprocess.run(
        ["make", "-n", target], cwd=str(REPO_ROOT), capture_output=True, text=True
    )


def _check_db_line() -> str:
    result = _dry_run("check-db")
    assert result.returncode == 0, result.stderr
    lines = [l for l in result.stdout.splitlines() if "check_coverage.py" in l]
    assert len(lines) == 1, result.stdout
    return lines[0]


class CheckCoverageCliFailsClosedTest(unittest.TestCase):
    def test_low_values_exit_1_with_threshold_named(self) -> None:
        with tempfile.TemporaryDirectory(prefix="be2-cov-") as tmp:
            result = _check(_write(Path(tmp) / "coverage.json", LOW))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("below 80.00%", result.stderr)
        self.assertNotIn("passed", result.stdout)

    def test_missing_report_exit_1_not_skipped(self) -> None:
        with tempfile.TemporaryDirectory(prefix="be2-cov-") as tmp:
            result = _check(Path(tmp) / "coverage.000.json")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("coverage gate failed", result.stderr)
        self.assertNotIn("passed", result.stdout)

    def test_passing_values_exit_0(self) -> None:
        with tempfile.TemporaryDirectory(prefix="be2-cov-") as tmp:
            result = _check(_write(Path(tmp) / "coverage.111.json", PASSING))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("coverage gate passed", result.stdout)

    def test_a_fixed_name_alone_guarantees_nothing(self) -> None:
        """光靠固定文件名挡不住旧产物：mtime 是三年前的报告照样过门。"""
        with tempfile.TemporaryDirectory(prefix="be2-cov-") as tmp:
            stale = _write(Path(tmp) / "coverage.json", PASSING)
            os.utime(stale, (STALE_MTIME, STALE_MTIME))
            result = _check(stale)
        self.assertEqual(result.returncode, 0, result.stderr)


class CheckDbUsesUniqueReportPerRunTest(unittest.TestCase):
    def test_makefile_defines_token_and_reuses_the_same_report(self) -> None:
        text = MAKEFILE.read_text(encoding="utf-8")
        self.assertIn("COV_TOKEN := $(shell date +%s%N)", text)
        self.assertIn("COV_REPORT := coverage.$(COV_TOKEN).json", text)
        # 原文 recipe 行里必须恰 3 处 $(COV_REPORT)：写 / test -f / 校验参数
        # （dry-run 输出里已被 make 展开，变量名不会出现，所以这里读原文）
        raw = [
            l
            for l in text.splitlines()
            if "check_coverage.py" in l and l.startswith("\t")
        ]
        self.assertEqual(len(raw), 1, raw)
        # 4 处 = 写 / test -f / 失败文案里的名字 / 校验参数，必须是同一个变量
        self.assertEqual(raw[0].count("$(COV_REPORT)"), 4, raw[0])
        self.assertNotIn("json:coverage.json", text)
        self.assertNotIn("check_coverage.py coverage.json", text)

    def test_dry_run_write_and_read_paths_are_identical(self) -> None:
        line = _check_db_line()
        written = re.search(r"--cov-report=json:(coverage\.\d+\.json)", line)
        self.assertIsNotNone(written, line)
        report = written.group(1)
        # 4 处 = 写 + test -f + 失败文案里的名字 + 校验参数；四处必须同一个令牌
        self.assertEqual(line.count(report), 4, line)
        self.assertIn(f"--cov-report=json:{report}", line)
        self.assertIn(f'test -f "{report}"', line)
        self.assertIn(f'check_coverage.py "{report}"', line)

    def test_token_differs_between_two_dry_runs(self) -> None:
        tokens = []
        for _ in range(2):
            match = re.search(r"coverage\.(\d+)\.json", _check_db_line())
            self.assertIsNotNone(match)
            tokens.append(match.group(1))
        self.assertNotEqual(tokens[0], tokens[1])

    def test_stale_fixed_path_in_service_dir_is_not_referenced(self) -> None:
        line = _check_db_line()
        self.assertNotIn(":coverage.json", line)
        self.assertNotIn("check_coverage.py coverage.json", line)
        self.assertIsNotNone(re.search(r"coverage\.\d+\.json", line))


if __name__ == "__main__":
    unittest.main()
