"""`scripts/check_ledger_volumes.py` 的两向验证（台账分卷机检）。

契约见 `docs/delivery/LEDGER-INDEX.md` 第五节。这里覆盖四组，缺一组都算没跑：

1. **假阳性**：存量 4 个同号主标题（按索引例外清单内容匹配）必须放行；
2. **假阴性**：新造同号、跨卷同号、例外被改名、未登记卷、登记卷缺失，必须各红一次；
3. **边界**：900,000 B 恰好红；899,999 B 与 700,000 B 只 WARN 不红（同一构造两向都跑）；
4. **fail-closed**：INDEX 缺失 exit 2；开卷行只校起始 § / 状态，封卷行才校全字段。

测试全部在临时目录里造树，只对真实仓库跑一条「happy path」，避免测试依赖工作区状态。
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "check_ledger_volumes.py"
REPO_ROOT = SCRIPT.parents[1]
HEADING_NUMBER = re.compile(r"^## §(\d+)", re.MULTILINE)

B_VOLUME = "LEDGER-2026-11-28.md"


def _heading(number: int, suffix: str = "") -> str:
    return f"## §{number}{suffix} · 2026-11-28 00:00 · 条目"


EXCEPTIONS = [_heading(n, suffix) for n, suffix in [
    (266, ""), (266, " 补充"), (275, ""), (275, " 落地"),
    (276, ""), (276, " 补注"), (276, " 补注②"),
]]


def _write_volume(path: Path, numbers, extras=(), size=None) -> int:
    body = "\n".join([_heading(n) for n in numbers] + list(extras)) + "\n"
    data = body.encode("utf-8")
    if size is not None:
        if size < len(data):
            raise ValueError(f"目标字节 {size} 小于正文 {len(data)}")
        data += b"x" * (size - len(data))
    path.write_bytes(data)
    return len(data)


def _build_index(rows, exceptions=()) -> str:
    lines = [
        "# 台账卷索引（测试样本）",
        "",
        "## 一、卷登记表（唯一入口）",
        "",
        "| 卷 | § 区间（实际最小–最大） | 条目数 | 字节（@ base） | 最近内容提交 | 状态 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name, start, end, count, size, status in rows:
        lines.append(f"| `{name}` | §{start}–§{end} | {count} | {size:,} | `abc1234` | {status} |")
    lines += ["", "```ledger-exceptions"]
    lines.extend(json.dumps([B_VOLUME, title], ensure_ascii=False) for title in exceptions)
    lines += ["```", "", "## 二、编号规则", "", "正文占位。", ""]
    return "\n".join(lines)


def _make_tree(tmp: str, volumes, exceptions=(), registry_override=None) -> Path:
    """volumes: {name: (numbers, extras, size)}；index 默认按实测自动生成登记行。"""
    root = Path(tmp)
    delivery = root / "docs" / "delivery"
    delivery.mkdir(parents=True)
    (delivery / "WORKTREE-REGISTER.md").write_text("# 独立册\n", encoding="utf-8")
    rows = []
    for name, (numbers, extras, size) in volumes.items():
        written = _write_volume(delivery / name, numbers, extras, size)
        text = (delivery / name).read_text(encoding="utf-8")
        numbers_seen = [int(match.group(1)) for match in HEADING_NUMBER.finditer(text)]
        rows.append((name, min(numbers_seen), max(numbers_seen), len(numbers_seen),
                     written, "开卷（测试）"))
    (delivery / "LEDGER-INDEX.md").write_text(
        _build_index(registry_override if registry_override is not None else rows, exceptions),
        encoding="utf-8",
    )
    return root


def _run(root: Path) -> "subprocess.CompletedProcess[str]":
    env = os.environ.copy()
    env["TMPDIR"] = "/var/tmp"
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root)],
        capture_output=True,
        text=True,
        env=env,
    )


class IndependentRegisterTest(unittest.TestCase):
    def test_register_byte_limits(self) -> None:
        name = "WORKTREE-REGISTER.md"
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(tmp, {B_VOLUME: ([10], (), None)})
            register = root / "docs/delivery" / name
            for size, rc, warn in [(699999, 0, False), (700000, 0, True),
                                   (899999, 0, True), (900000, 1, False)]:
                with self.subTest(size=size):
                    register.write_bytes(b"x" * size)
                    self.assertEqual(register.stat().st_size, size)
                    run = _run(root)
                    self.assertEqual(run.returncode, rc, run.stdout)
                    self.assertIn(f"{name} 实测={size} B", run.stdout)
                    self.assertEqual(f"WARN 软阈值：{name}" in run.stdout, warn)
                    self.assertEqual(f"VOLUME-TOO-LARGE: {name}" in run.stdout, rc == 1)

    def test_fixed_register_is_required(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(tmp, {B_VOLUME: ([10], (), None)})
            register = root / "docs/delivery/WORKTREE-REGISTER.md"
            self.assertEqual(register.resolve().parent, Path(tmp).resolve() / "docs/delivery")
            register.unlink()
            run = _run(root)
            self.assertEqual(run.returncode, 1, run.stdout)
            self.assertIn("REGISTER-MISSING", run.stdout)


class RealRepositoryTest(unittest.TestCase):
    def test_real_repository_passes_with_soft_warning(self) -> None:
        result = _run(REPO_ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)
        self.assertIn("BRANCH-ARCHIVE.md", result.stdout)
        self.assertIn("LEDGER-2026-11-28.md", result.stdout)
        # 现盘 A 卷 ≥700,000 B：只 WARN，不许红（否则每跑一次门禁都红）。
        self.assertIn("WARN 软阈值", result.stdout)


class FalsePositiveTest(unittest.TestCase):
    """存量例外不能被判红。"""

    def test_existing_exceptions_are_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(
                tmp,
                {"LEDGER-2026-11-28.md": (
                    [250, 266, 275, 276],
                    [_heading(266, " 补充"), _heading(275, " 落地"),
                     _heading(276, " 补注"), _heading(276, " 补注②")],
                    None,
                )},
                exceptions=EXCEPTIONS,
            )
            result = _run(root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: PASS", result.stdout)

    def test_index_file_itself_is_not_a_volume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(tmp, {"LEDGER-2026-11-28.md": ([10], (), None)})
            result = _run(root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class FalseNegativeTest(unittest.TestCase):
    """新同号 / 跨卷同号 / 例外改名 / 未登记 / 缺失，必须各红一次。"""

    def test_new_same_number_heading_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(
                tmp,
                {"LEDGER-2026-11-28.md": ([10, 266, 266], (), None)},
                exceptions=EXCEPTIONS,
            )
            result = _run(root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("VOLUME-DUPLICATE", result.stdout)

    def test_new_heading_under_exception_number_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(
                tmp,
                {"LEDGER-2026-11-28.md": ([10, 266], [_heading(266, " 新造主标题")], None)},
                exceptions=EXCEPTIONS,
            )
            result = _run(root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("VOLUME-DUPLICATE", result.stdout)

    def test_renamed_exception_heading_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(
                tmp,
                {"LEDGER-2026-11-28.md": ([10, 266], [_heading(266, " 补记")], None)},
                exceptions=EXCEPTIONS,
            )
            result = _run(root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("VOLUME-EXCEPTION-MISMATCH", result.stdout)

    def test_suffix_change_then_restore(self) -> None:
        title = _heading(266, " 补充") + " `a|b`"
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(tmp, {B_VOLUME: ([10], [title], None)}, [title])
            path = root / "docs/delivery" / B_VOLUME
            original = path.read_bytes()
            self.assertEqual(_run(root).returncode, 0)
            for changed in [title + "改名", title + " ", title.replace("266", "0266")]:
                with self.subTest(changed=changed):
                    path.write_bytes(original.replace(title.encode(), changed.encode()))
                    result = _run(root)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn("VOLUME-EXCEPTION-MISMATCH", result.stdout)
            path.write_bytes(original)
            self.assertEqual(_run(root).returncode, 0)

    def test_same_title_only_in_wrong_volume_fails(self) -> None:
        title = _heading(266)
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(tmp, {B_VOLUME: ([10], (), None),
                                    "BRANCH-ARCHIVE.md": ([266], (), None)}, [title])
            result = _run(root)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("VOLUME-EXCEPTION-MISMATCH", result.stdout)

    def test_entire_exception_number_missing_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(tmp, {B_VOLUME: ([10], (), None)}, [_heading(266)])
            result = _run(root)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("VOLUME-EXCEPTION-MISMATCH", result.stdout)

    def test_unregistered_volume_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(
                tmp,
                {
                    "LEDGER-2026-11-28.md": ([10, 11], (), None),
                    "LEDGER-2026-11-29.md": ([12], (), None),
                },
                registry_override=[("LEDGER-2026-11-28.md", 10, 11, 2, 0, "开卷")],
            )
            result = _run(root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("VOLUME-UNREGISTERED", result.stdout)
        self.assertIn("LEDGER-2026-11-29.md", result.stdout)

    def test_registered_missing_volume_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(
                tmp,
                {"LEDGER-2026-11-28.md": ([10], (), None)},
                registry_override=[
                    ("LEDGER-2026-11-28.md", 10, 10, 1, 0, "开卷"),
                    ("LEDGER-2026-11-27.md", 1, 9, 9, 100, "已封卷"),
                ],
            )
            result = _run(root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("VOLUME-MISSING", result.stdout)

    def test_cross_volume_duplicate_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(
                tmp,
                {
                    "BRANCH-ARCHIVE.md": ([10, 11], (), None),
                    "LEDGER-2026-11-28.md": ([10], (), None),
                },
            )
            result = _run(root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("VOLUME-CROSS-DUPLICATE", result.stdout)


class ByteThresholdTest(unittest.TestCase):
    """边界两向各跑一次：≥900,000 红；700,000–899,999 只 WARN。"""

    def _tree_at(self, tmp: str, size: int) -> Path:
        return _make_tree(tmp, {"LEDGER-2026-11-28.md": ([10], (), size)})

    def test_hard_threshold_exactly_900000_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = _run(self._tree_at(tmp, 900_000))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("VOLUME-TOO-LARGE", result.stdout)
        self.assertIn("900000", result.stdout)

    def test_just_below_hard_threshold_warns_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = _run(self._tree_at(tmp, 899_999))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("WARN 软阈值", result.stdout)
        self.assertIn("RESULT: PASS", result.stdout)

    def test_soft_threshold_exactly_700000_warns_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = _run(self._tree_at(tmp, 700_000))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("WARN 软阈值", result.stdout)

    def test_below_soft_threshold_has_no_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = _run(self._tree_at(tmp, 699_999))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("WARN 软阈值", result.stdout)


class FailClosedTest(unittest.TestCase):
    def test_missing_index_exit_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs" / "delivery").mkdir(parents=True)
            _write_volume(root / "docs" / "delivery" / "LEDGER-2026-11-28.md", [10])
            result = _run(root)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("缺索引", result.stderr)

    def test_missing_delivery_dir_exit_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = _run(Path(tmp))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_open_volume_only_checks_start_and_status(self) -> None:
        """开卷行的区间尾 / 条目数 / 字节允许漂移（索引是 @base 快照）。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(
                tmp,
                {"LEDGER-2026-11-28.md": ([10, 11], (), None)},
                registry_override=[("LEDGER-2026-11-28.md", 10, 999, 12345, 1, "开卷")],
            )
            result = _run(root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_sealed_volume_freezes_all_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(
                tmp,
                {"LEDGER-2026-11-27.md": ([1, 2], (), None)},
            )
            # 先按实测拿到正确行，再构造封卷的错误计数。
            delivery = root / "docs" / "delivery"
            actual = (delivery / "LEDGER-2026-11-27.md").stat().st_size
            (delivery / "LEDGER-INDEX.md").write_text(
                _build_index([("LEDGER-2026-11-27.md", 1, 2, 3, actual, "已封卷")]),
                encoding="utf-8",
            )
            result = _run(root)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("VOLUME-FIELD-MISMATCH", result.stdout)

    def test_sealed_volume_correct_fields_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = _make_tree(
                tmp,
                {"LEDGER-2026-11-27.md": ([1, 2], (), None)},
            )
            delivery = root / "docs" / "delivery"
            actual = (delivery / "LEDGER-2026-11-27.md").stat().st_size
            (delivery / "LEDGER-INDEX.md").write_text(
                _build_index([("LEDGER-2026-11-27.md", 1, 2, 2, actual, "已封卷")]),
                encoding="utf-8",
            )
            result = _run(root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
