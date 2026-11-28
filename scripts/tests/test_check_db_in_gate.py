"""check-db 的「迁移三段必须在锁内」这条约束的守护测试。

背景：`alembic upgrade → downgrade → upgrade` 三段连真实库。它曾经留在 Makefile 里，
于是发生在取 wa-test 锁**之前**——两次经批准的运行重叠时 schema 仍可能相撞。

本文件守三件事，都不跑 check-db、不建库：
  1. Makefile 里不再出现 alembic（迁移只在脚本里，脚本只在锁内被调用）；
  2. 脚本内部顺序正确（三段 → pytest → 报告存在性 → 覆盖率校验）；
  3. **最硬的一条**：假 wa-test 返回 75（没拿到锁）时，`uv` 被调用次数必须是 0
     —— 证明「拿不到锁就一行迁移都不跑」，而不是「跑了再说」。

第 3 条用假 `uv` 记录调用；`uv` 是 script 里所有连库动作的唯一入口，所以日志为空
就等价于「没有任何一步被执行」。
"""

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MAKEFILE = REPO_ROOT / "Makefile"
SCRIPT = REPO_ROOT / "scripts" / "check_db_in_gate.sh"


def _check_db_block() -> list[str]:
    text = MAKEFILE.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(text) if line.startswith("check-db:"))
    block: list[str] = []
    for line in text[start + 1:]:
        if line and not line.startswith("\t"):
            break
        block.append(line)
    return block


def _write_exec(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _stub_env(bindir: Path, uv_log: Path, wa_test_body: str) -> dict[str, str]:
    """造一套只够跑 check-db 前几步的假工具链。

    - `uv` 只记录调用、恒 0；
    - `pnpm` 只为过工具守卫；
    - `wa-test` 由调用方给行为（75 = 没拿到锁；0 = 记录 argv 后放行）。
    """
    _write_exec(bindir / "uv", f'#!/bin/sh\necho "$@" >> "{uv_log}"\nexit 0\n')
    _write_exec(bindir / "pnpm", "#!/bin/sh\nexit 0\n")
    wa_test = _write_exec(bindir / "wa-test", wa_test_body)
    env = dict(os.environ)
    env.update(
        {
            "PATH": f"{bindir}:/usr/bin:/bin",
            "WA_TEST": str(wa_test),
            "ALLOW_FULL_DB": "1",
            "DATABASE_URL": "mysql+pymysql://root:root@127.0.0.1:3306/wa_gate_probe_test",
            "COV_REPORT": "coverage.test-only.json",
            "TMPDIR": "/var/tmp",
        }
    )
    return env


class CheckDbKeepsMigrationsBehindTheGateTest(unittest.TestCase):
    def test_makefile_has_no_migration_commands(self) -> None:
        text = MAKEFILE.read_text(encoding="utf-8")
        self.assertNotIn("alembic", text, "迁移必须收在脚本里，不能留在 Makefile")
        block = _check_db_block()
        wa_lines = [line for line in block if "$(WA_TEST)" in line]
        self.assertEqual(len(wa_lines), 1, block)
        self.assertIn("WA_TEST_TYPE=pytest", wa_lines[0])
        self.assertIn("scripts/check_db_in_gate.sh", wa_lines[0])
        self.assertIn('COV_REPORT="$(COV_REPORT)"', wa_lines[0])

    def test_script_order_and_fail_fast(self) -> None:
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("set -euo pipefail", text)
        # 锚点只用「只会出现在可执行代码里」的串：头注释里也写了 alembic upgrade head，
        # 用它当锚点会把自己骗过去（第一版就这么错了一次）。
        order = [
            'STEP="alembic upgrade head"',
            'STEP="alembic downgrade 91fc1cc2c8c1"',
            'STEP="alembic upgrade head（回到 head）"',
            'STEP="pytest 全量',
            'if [ ! -f "$COV_REPORT" ]',
            'STEP="check_coverage.py',
        ]
        positions = [text.index(marker) for marker in order]
        self.assertEqual(positions, sorted(positions), positions)
        self.assertIn("DB_GATE_FAIL", text)
        # 「已并发安全」只能以禁令形式出现（头注释里的警告），不能作为结论出现
        verdict_lines = [
            line for line in text.splitlines() if "已并发安全" in line and "不得写成" not in line
        ]
        self.assertEqual(verdict_lines, [], verdict_lines)

    def test_no_lock_means_zero_database_steps(self) -> None:
        """没拿到锁（wa-test 返回 75）→ uv 调用次数必须是 0。"""
        with tempfile.TemporaryDirectory(prefix="gate-stub-") as tmp:
            bindir = Path(tmp)
            uv_log = bindir / "uv.log"
            env = _stub_env(bindir, uv_log, "#!/bin/sh\necho '[wa-test] 75' >&2\nexit 75\n")
            result = subprocess.run(
                ["make", "check-db"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                env=env,
            )
            calls = uv_log.read_text(encoding="utf-8").splitlines() if uv_log.exists() else []
        self.assertNotEqual(result.returncode, 0, "没拿到锁时必须非 0")
        self.assertEqual(calls, [], f"拿不到锁却调用了 uv：{calls}")
        self.assertIn("75", result.stdout + result.stderr)

    def test_gate_receives_the_script_not_inline_commands(self) -> None:
        """wa-test 的 argv 必须是 `bash scripts/check_db_in_gate.sh`，不能内联迁移命令。"""
        with tempfile.TemporaryDirectory(prefix="gate-stub-") as tmp:
            bindir = Path(tmp)
            uv_log = bindir / "uv.log"
            argv_log = bindir / "wa-test.argv"
            env = _stub_env(
                bindir,
                uv_log,
                f'#!/bin/sh\nprintf "%s\\n" "$@" > "{argv_log}"\nexit 0\n',
            )
            result = subprocess.run(
                ["make", "check-db"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                env=env,
            )
            argv = argv_log.read_text(encoding="utf-8").splitlines() if argv_log.exists() else []
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertGreaterEqual(len(argv), 2, argv)
        self.assertEqual(argv[0], "bash")
        self.assertTrue(argv[1].endswith("scripts/check_db_in_gate.sh"), argv)
        self.assertNotIn("alembic", " ".join(argv))
        self.assertNotIn("pytest", " ".join(argv))


def _run_script(env_extra: dict[str, str], uv_body: str) -> tuple["subprocess.CompletedProcess[str]", list[str]]:
    """直接跑脚本（绕过 make），用假 uv 记录每次调用。不连库、不建库。"""
    with tempfile.TemporaryDirectory(prefix="gate-direct-") as tmp:
        bindir = Path(tmp)
        uv_log = bindir / "uv.log"
        _write_exec(bindir / "uv", uv_body.format(log=uv_log))
        env = dict(os.environ)
        env.pop("DATABASE_URL", None)
        env.pop("COV_REPORT", None)
        env.update({"PATH": f"{bindir}:/usr/bin:/bin", "TMPDIR": "/var/tmp"})
        env.update(env_extra)
        result = subprocess.run(
            ["/bin/bash", str(SCRIPT)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            env=env,
        )
        calls = uv_log.read_text(encoding="utf-8").splitlines() if uv_log.exists() else []
    return result, calls


_UV_ALWAYS_OK = '#!/bin/sh\necho "$@" >> "{log}"\nexit 0\n'


class CheckDbEnvChecksPrecedeDbActionsTest(unittest.TestCase):
    """P2/P3（合后追认的小修）：环境校验先于任何连库动作；错误路径不越界查 revision。"""

    def test_static_order_env_checks_before_any_uv_call(self) -> None:
        text = SCRIPT.read_text(encoding="utf-8")
        url_at = text.index("DATABASE_URL 未设置")
        report_at = text.index(': "${COV_REPORT:?')
        first_uv = text.index("uv run python -c")
        self.assertLess(url_at, report_at)
        self.assertLess(report_at, first_uv, "COV_REPORT 校验必须早于第一次 uv 调用")

    def test_missing_cov_report_is_refused_before_db_action(self) -> None:
        """绕过 make、只设了 _test 库但没传 COV_REPORT → 必须在迁移前拒绝，uv 调用 0 次。"""
        result, calls = _run_script(
            {"DATABASE_URL": "mysql+pymysql://root:root@127.0.0.1:3306/wa_gate_probe_test"},
            _UV_ALWAYS_OK,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("COV_REPORT 未传入", result.stderr)
        self.assertEqual(calls, [], f"环境缺变量时不该调用 uv：{calls}")

    def test_schema_assert_failure_does_not_probe_revision(self) -> None:
        """库名断言失败时不许再 `alembic current`（那会连一个不是 _test 的库）。"""
        failing_uv = (
            '#!/bin/sh\necho "$@" >> "{log}"\n'
            'case "$*" in *"python -c"*) exit 1 ;; esac\nexit 0\n'
        )
        result, calls = _run_script(
            {
                "DATABASE_URL": "mysql+pymysql://root:root@127.0.0.1:3306/wa_not_isolated",
                "COV_REPORT": "coverage.test-only.json",
            },
            failing_uv,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(any("python -c" in c for c in calls), calls)
        self.assertFalse(
            any("alembic" in c for c in calls), f"错误路径越界查了 revision：{calls}"
        )
        self.assertIn("DB_GATE_FAIL", result.stderr)

    def test_revision_probe_flag_set_only_after_schema_assert(self) -> None:
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('if [ "${DB_TOUCH_OK:-0}" = "1" ]', text)
        self.assertLess(
            text.index("uv run python -c"),
            text.index("DB_TOUCH_OK=1"),
            "标记位只能在库名断言之后置 1",
        )


if __name__ == "__main__":
    unittest.main()
