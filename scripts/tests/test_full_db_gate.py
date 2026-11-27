"""scripts/require_full_db_approval.sh 的两向验证。

这道闸的意义只有一条：**不设 ALLOW_FULL_DB=1 时，`make check-db` 必须在启动任何
pytest/连库之前就拒绝**。所以测试盯的是退出码与文案，而不是"跑没跑通"。

严格比较 `= "1"`：`ALLOW_FULL_DB=true` / `0` / 空 都不放行，避免"看着像真"的值放行全量。

2026-11-28 §248 补第二道：放行之后仍必须拿得到并发闸门 `WA_TEST`，
否则那次全量 pytest 在 `wa-test` 看来不存在，会与别人的 gated 跑并行 —— 缺失即拒绝，绝不静默裸跑。
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "require_full_db_approval.sh"
REPO_ROOT = SCRIPT.parents[1]

WA_TEST_DEFAULT = Path(
    os.environ.get("WA_TEST", "/home/biaogeai002/.local/bin/wa-test")
)

_USE_STUB = object()  # 哨兵：默认拿一个临时可执行桩，避免依赖本机 wa-test 路径
_TEMP: "tempfile.TemporaryDirectory[str] | None" = None
_STUB: Path


def setUpModule() -> None:
    global _TEMP, _STUB
    _TEMP = tempfile.TemporaryDirectory(prefix="be2-s248-gate-")
    _STUB = Path(_TEMP.name) / "wa-test-stub"
    _STUB.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    _STUB.chmod(0o755)


def tearDownModule() -> None:
    if _TEMP is not None:
        _TEMP.cleanup()


def _run(
    allow_value: str | None, wa_test: object = _USE_STUB
) -> "subprocess.CompletedProcess[str]":
    env = dict(os.environ)
    env.pop("ALLOW_FULL_DB", None)
    env.pop("WA_TEST", None)
    if allow_value is not None:
        env["ALLOW_FULL_DB"] = allow_value
    if wa_test is _USE_STUB:
        env["WA_TEST"] = str(_STUB)
    elif wa_test is not None:
        env["WA_TEST"] = str(wa_test)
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
        body_at = next(i for i, l in enumerate(block) if "$(WA_TEST)" in l)
        self.assertLess(gate_at, body_at)
        self.assertIn("check_toolchain.sh", block[0])
        # §251(⑤)：迁移三段与 pytest 已收进锁内脚本，Makefile 里不该再有连库命令
        self.assertNotIn("alembic", "\n".join(block))
        self.assertNotIn("uv run pytest", "\n".join(block))


class FullDbGateRequiresConcurrencyGateTest(unittest.TestCase):
    """§248：放行之后仍必须拿得到 wa-test，否则等于放行一次绕开并发锁的裸全量。"""

    def test_allow_without_usable_wa_test_is_refused(self) -> None:
        nonexistent = Path(tempfile.gettempdir()) / "be2-s248-missing-wa-test"
        self.assertFalse(nonexistent.exists())
        for label, value in (
            ("unset", None),
            ("nonexistent", str(nonexistent)),
            ("non_executable", str(REPO_ROOT / "Makefile")),
            ("empty", ""),
        ):
            with self.subTest(case=label):
                result = _run("1", value)
                combined = result.stdout + result.stderr
                self.assertEqual(result.returncode, 2, f"{label}: {combined}")
                self.assertIn("ENV", result.stderr, label)
                self.assertIn("WA_TEST", result.stderr, label)
                # 拒绝发生在上面的「已放行」行之前，也绝不出现任何裸跑痕迹
                self.assertNotIn("DB_GATE", combined, label)
                self.assertNotIn("uv run", combined, label)
                self.assertNotIn("REQUIRE_MYSQL_TESTS", combined, label)

    def test_allow_with_executable_wa_test_continues(self) -> None:
        result = _run("1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("DB_GATE", result.stdout)
        self.assertEqual(result.stderr, "")


class CheckDbPytestIsWrappedByTheGateTest(unittest.TestCase):
    """Makefile 侧：包的是带 REQUIRE_MYSQL_TESTS 前缀的那句 pytest，不是"末尾那句"。"""

    def _check_db_block(self) -> list[str]:
        lines = (REPO_ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
        start = next(i for i, l in enumerate(lines) if l.startswith("check-db:"))
        block = []
        for line in lines[start + 1:]:
            if line and not line.startswith("\t"):
                break
            block.append(line)
        return block

    def test_makefile_exports_the_gate_path(self) -> None:
        makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn(
            "export WA_TEST ?= /home/biaogeai002/.local/bin/wa-test", makefile
        )
        # §251(⑤) 之后 Makefile 里只剩 check-fast 的无库单测；全量那句在锁内脚本里
        self.assertEqual(makefile.count("uv run pytest"), 1)
        script = (REPO_ROOT / "scripts" / "check_db_in_gate.sh").read_text(encoding="utf-8")
        self.assertEqual(script.count("REQUIRE_MYSQL_TESTS=1 uv run pytest"), 1)

    def test_pytest_segment_goes_through_the_gate(self) -> None:
        """§251(⑤)：pytest 不再直接写在 Makefile 里，而是整段脚本交给 wa-test。"""
        block = self._check_db_block()
        gate_lines = [l for l in block if "$(WA_TEST)" in l]
        self.assertEqual(len(gate_lines), 1, block)
        line = gate_lines[0]
        self.assertIn("WA_TEST_TYPE=pytest", line)
        self.assertIn("bash scripts/check_db_in_gate.sh", line)
        self.assertIn("TMPDIR=/var/tmp", line)
        script = (REPO_ROOT / "scripts" / "check_db_in_gate.sh").read_text(encoding="utf-8")
        self.assertIn("REQUIRE_MYSQL_TESTS=1 uv run pytest", script)
        # 迁移与 pytest 必须同一进程树：脚本里三段迁移都在 pytest 之前
        # （锚点用 STEP 标签：头注释里也提到了 alembic/pytest，用裸命令串会把自己骗过去）
        self.assertLess(
            script.index('STEP="alembic upgrade head"'),
            script.index('STEP="pytest 全量'),
        )
        self.assertLess(
            script.index('STEP="alembic downgrade 91fc1cc2c8c1"'),
            script.index('STEP="pytest 全量'),
        )

    def test_make_dry_run_puts_the_gate_before_pytest(self) -> None:
        """`make -n` 只打印不执行 recipe，安全；它同时验证 `$(WA_TEST)` 真的展开成了绝对路径。"""
        check_db = subprocess.run(
            ["make", "-n", "check-db"],
            capture_output=True,
            text=True,
            cwd=str(REPO_ROOT),
        )
        self.assertEqual(check_db.returncode, 0, check_db.stderr)
        self.assertEqual(
            [l for l in check_db.stdout.splitlines() if "uv run pytest" in l], [],
            "全量 pytest 已收进锁内脚本，dry-run 里不该再出现裸 pytest 行",
        )
        gate_lines = [
            l for l in check_db.stdout.splitlines() if "check_db_in_gate.sh" in l
        ]
        self.assertEqual(len(gate_lines), 1, check_db.stdout)
        self.assertIn("/home/biaogeai002/.local/bin/wa-test bash", gate_lines[0])
        self.assertIn("WA_TEST_TYPE=pytest", gate_lines[0])
        self.assertIn("TMPDIR=/var/tmp", gate_lines[0])

        # check-fast 的无库单测不经闸门（它本来就只跑 tests/unit，不该抢 pytest 槽位）
        check_fast = subprocess.run(
            ["make", "-n", "check-fast"],
            capture_output=True,
            text=True,
            cwd=str(REPO_ROOT),
        )
        self.assertEqual(check_fast.returncode, 0, check_fast.stderr)
        unit_lines = [l for l in check_fast.stdout.splitlines() if "--no-cov tests/unit" in l]
        self.assertEqual(len(unit_lines), 1)
        self.assertNotIn("wa-test", unit_lines[0])


@unittest.skipUnless(
    os.access(WA_TEST_DEFAULT, os.X_OK),
    f"本机没有并发闸门 {WA_TEST_DEFAULT}（CI 上没有），这条只在有闸门的机器上跑",
)
class ConcurrencyGatePropagatesExitCodeTest(unittest.TestCase):
    """§248 验收④：闸门必须透传真实退出码，不能把失败吞成 0。"""

    def test_failing_command_exit_code_is_propagated(self) -> None:
        with tempfile.TemporaryDirectory(prefix="be2-s248-lock-") as lockdir:
            env = dict(os.environ)
            env["WA_TEST_LOCKDIR"] = lockdir  # 隔离锁目录，不去抢真槽位
            env["WA_TEST_WAIT"] = "20"
            result = subprocess.run(
                [str(WA_TEST_DEFAULT), "/bin/sh", "-c", "exit 2", "pytest"],
                capture_output=True,
                text=True,
                env=env,
            )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("类型锁已取得：pytest", result.stderr)
        self.assertIn("released (exit 2)", result.stderr)


if __name__ == "__main__":
    unittest.main()
