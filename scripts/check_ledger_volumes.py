#!/usr/bin/env python3
"""台账分卷机检（`docs/delivery/LEDGER-INDEX.md` 契约第二笔）。

契约在 `docs/delivery/LEDGER-INDEX.md`，本脚本只做机检三项：

1. **`## §N` 主标题全局唯一**。索引「一、卷登记表」下方的例外清单按**标题内容精确放行**
   存量同号续写块：卷名及原始 Markdown 标题整行必须相等，每项恰好命中一次。
2. **索引覆盖**：`docs/delivery/` 下每个 `BRANCH-ARCHIVE.md` 与 `LEDGER-*.md`
   （`LEDGER-INDEX.md` 自身除外）都必须在「一、卷登记表」登记；登记卷必须存在；
   同一个 § 号不得跨卷出现。
3. **每卷字节**：实测大小 ≥ 900,000 B 硬阈值即红；≥ 700,000 B 只 WARN 不红。
   **阈值读文件实际大小**；索引里的字节列只是 `@ base` 快照，开卷行不比对。

索引字段校验分两档（避免每笔都漂）：

- **开卷**（状态不以「封卷」开头）：只校卷名、起始 §、状态非空；
- **封卷**（状态含「封卷」）：区间、条目数、字节冻结，必须与实测一致。

退出码：0 = 通过（可有 WARN）；1 = 违反契约；2 = 无法运行（缺索引/目录/不可读）。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HARD_LIMIT = 900_000
SOFT_LIMIT = 700_000
DELIVERY_DIR = Path("docs/delivery")
INDEX_NAME = "LEDGER-INDEX.md"
ARCHIVE_NAME = "BRANCH-ARCHIVE.md"
REGISTER_NAME = "WORKTREE-REGISTER.md"
TITLE_RE = re.compile(r"^## §(\d+)(.*)$")
RANGE_RE = re.compile(r"§\s*(\d+)\s*[–—\-~]\s*§\s*(\d+)")
ExceptionKey = tuple[str, str]
VOLDIR_OK = ("BRANCH-ARCHIVE.md", "LEDGER-")


class Violation:
    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail

    def __str__(self) -> str:
        return f"{self.code}: {self.detail}"


def _cells(line: str) -> list[str]:
    return [cell.strip().strip("`").strip() for cell in line.strip().strip("|").split("|")]


def _tables(lines: list[str]) -> list[tuple[list[str], list[list[str]]]]:
    """返回 [(header, rows)]；只认有两行（表头 + 分隔行）的 markdown 表。"""
    tables: list[tuple[list[str], list[list[str]]]] = []
    block: list[str] = []
    for line in lines + ["\n"]:
        if line.lstrip().startswith("|"):
            block.append(line)
            continue
        if len(block) >= 2:
            header = _cells(block[0])
            sep = _cells(block[1])
            if sep and all(set(cell) <= set("-: ") for cell in sep):
                tables.append((header, [_cells(row) for row in block[2:]]))
        block = []
    return tables


def _section_one(text: str) -> list[str]:
    start = None
    for index, line in enumerate(text.splitlines()):
        if line.startswith("## 一、"):
            start = index + 1
            continue
        if start is not None and line.startswith("## ") and not line.startswith("## 一、"):
            return text.splitlines()[start:index]
    if start is None:
        return []
    return text.splitlines()[start:]


def _parse_int(value: str) -> int | None:
    digits = re.sub(r"[,_\s]", "", value)
    try:
        return int(digits)
    except ValueError:
        return None


class RegistryEntry:
    def __init__(self, name: str, start: int, end: int, count: int | None,
                 size: int | None, status: str) -> None:
        self.name = name
        self.start = start
        self.end = end
        self.count = count
        self.size = size
        self.status = status

    @property
    def sealed(self) -> bool:
        return "封卷" in self.status


def parse_index(text: str) -> tuple[list[RegistryEntry], list[ExceptionKey], list[str]]:
    """返回 (登记行, 例外 [(卷名, 完整标题)], 解析问题)。"""
    problems: list[str] = []
    registry: list[RegistryEntry] = []
    exceptions: list[ExceptionKey] = []
    for header, rows in _tables(_section_one(text)):
        if header and header[0] == "卷":
            for row in rows:
                if len(row) < 6:
                    problems.append(f"登记行字段不足 6 列：{row}")
                    continue
                match = RANGE_RE.search(row[1])
                if not match:
                    problems.append(f"登记行区间不可解析：{row[0]} / {row[1]}")
                    continue
                registry.append(RegistryEntry(
                    name=row[0],
                    start=int(match.group(1)),
                    end=int(match.group(2)),
                    count=_parse_int(row[2]),
                    size=_parse_int(row[3]),
                    status=row[5],
                ))
    section = _section_one(text)
    markers = [i for i, line in enumerate(section) if line == "```ledger-exceptions"]
    if len(markers) != 1:
        problems.append("须有且仅有一个 ledger-exceptions 例外清单")
    else:
        for line in section[markers[0] + 1:]:
            if line == "```":
                break
            try:
                pair = json.loads(line)
            except ValueError:
                pair = None
            if (not isinstance(pair, list) or len(pair) != 2
                    or not all(isinstance(x, str) for x in pair)
                    or not TITLE_RE.fullmatch(pair[1])):
                problems.append(f"不可解析的例外行：{line}")
                continue
            key = (pair[0], pair[1])
            if key in exceptions:
                problems.append(f"例外清单重复：{key}")
            exceptions.append(key)
        else:
            problems.append("例外清单缺少结束标记")
    return registry, exceptions, problems


def _volume_files(root: Path) -> list[Path]:
    base = root / DELIVERY_DIR
    files: list[Path] = []
    if not base.is_dir():
        return files
    for path in sorted(base.glob("LEDGER-*.md")):
        if path.name != INDEX_NAME:
            files.append(path)
    archive = base / ARCHIVE_NAME
    if archive.is_file():
        files.append(archive)
    return files


def _scan_headings(path: Path) -> tuple[list[tuple[int, int, str]], str | None]:
    """返回 ([(行号, §号, 标题内容)], 读取错误)。"""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [], str(exc)
    headings: list[tuple[int, int, str]] = []
    for line_no, line in enumerate(text.split("\n"), 1):
        match = TITLE_RE.match(line)
        if match:
            number = int(match.group(1))
            headings.append((line_no, number, line))
    return headings, None


def check(root: Path) -> tuple[list[Violation], list[str], list[str]]:
    """返回 (违反项, WARN 行, 信息行)。"""
    violations: list[Violation] = []
    warnings: list[str] = []
    info: list[str] = []

    base = root / DELIVERY_DIR
    if not base.is_dir():
        print(f"无法运行：缺目录 {base}", file=sys.stderr)
        raise SystemExit(2)
    index_path = base / INDEX_NAME
    if not index_path.is_file():
        print(f"无法运行：缺索引 {index_path}", file=sys.stderr)
        raise SystemExit(2)
    try:
        index_text = index_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"无法运行：索引不可读（{exc}）", file=sys.stderr)
        raise SystemExit(2) from exc

    registry, exceptions, problems = parse_index(index_text)
    for problem in problems:
        violations.append(Violation("VOLUME-INDEX-PARSE", problem))
    if not registry:
        violations.append(Violation("VOLUME-REGISTRY-EMPTY", "「一、卷登记表」没有可解析的登记行"))

    files = _volume_files(root)
    if not files:
        violations.append(Violation("VOLUME-NONE", "docs/delivery 下没有任何台账卷"))

    # ── 2. 索引覆盖
    registered = {entry.name: entry for entry in registry}
    present = {path.name: path for path in files}
    for name in sorted(set(present) - set(registered)):
        violations.append(Violation("VOLUME-UNREGISTERED", f"{name} 未在索引登记"))
    for name in sorted(set(registered) - set(present)):
        violations.append(Violation("VOLUME-MISSING", f"索引登记了 {name}，但文件不存在"))

    headings: dict[str, list[tuple[int, int, str]]] = {}
    sizes: dict[str, int] = {}
    for name, path in sorted(present.items()):
        scanned, error = _scan_headings(path)
        if error:
            violations.append(Violation("VOLUME-UNREADABLE", f"{name}: {error}"))
            continue
        headings[name] = scanned
        sizes[name] = path.stat().st_size
        if not scanned:
            violations.append(Violation("VOLUME-NO-HEADINGS", f"{name} 没有任何 `## §N` 主标题"))

    # ── 1. 主标题唯一（例外按内容精确放行）
    exceptions_by_num: dict[int, set[ExceptionKey]] = {}
    for name, title in exceptions:
        match = TITLE_RE.fullmatch(title)
        assert match is not None  # parse_index validates each key
        exceptions_by_num.setdefault(int(match.group(1)), set()).add((name, title))
    by_number: dict[int, list[tuple[str, int, str]]] = {}
    for name, scanned in headings.items():
        for line_no, number, title in scanned:
            by_number.setdefault(number, []).append((name, line_no, title))

    for number in sorted(by_number.keys() | exceptions_by_num.keys()):
        entries = by_number.get(number, [])
        volumes = {entry[0] for entry in entries}
        if len(volumes) > 1:
            detail = "、".join(f"{name}:{line_no}" for name, line_no, _ in entries)
            violations.append(Violation(
                "VOLUME-CROSS-DUPLICATE", f"§{number} 跨卷出现（{detail}）"))

        expected = exceptions_by_num.get(number, [])
        if expected:
            for volume, title in sorted(expected):
                hits = [entry for entry in entries if (entry[0], entry[2]) == (volume, title)]
                places = "、".join(f"{name}:{line_no}" for name, line_no, _ in hits) or "无"
                if len(hits) > 1:
                    # 例外行本身被复制成多行，同样属于「同一 §N 多个主标题」。
                    violations.append(Violation(
                        "VOLUME-DUPLICATE",
                        f"例外标题 `{volume}: {title}` 出现 {len(hits)} 次（{places}）"))
                elif not hits:
                    violations.append(Violation(
                        "VOLUME-EXCEPTION-MISMATCH",
                        f"例外标题 `{volume}: {title}` 未在登记卷命中（改标题必须同笔改清单）"))
            for name, line_no, title in entries:
                if (name, title) not in expected:
                    violations.append(Violation(
                        "VOLUME-DUPLICATE",
                        f"§{number} 的清单外同号主标题 {name}:{line_no} `{title}`"))
        elif len(entries) != 1:
            places = "、".join(f"{name}:{line_no}" for name, line_no, _ in entries)
            violations.append(Violation(
                "VOLUME-DUPLICATE", f"§{number} 出现 {len(entries)} 次（{places}）"))

    # ── 索引字段 + 3. 字节阈值
    for name, entry in sorted(registered.items()):
        if not headings.get(name):
            continue
        scanned = headings[name]
        actual_min = min(number for _, number, _ in scanned)
        actual_max = max(number for _, number, _ in scanned)
        info.append(
            f"{name} §{actual_min}–§{actual_max} 主标题={len(scanned)} "
            f"实测={sizes[name]} B [{entry.status}]"
        )
        if entry.sealed:
            if entry.start != actual_min or entry.end != actual_max:
                violations.append(Violation(
                    "VOLUME-FIELD-MISMATCH",
                    f"{name} 封卷区间登记 §{entry.start}–§{entry.end}，"
                    f"实测 §{actual_min}–§{actual_max}"))
            if entry.count != len(scanned):
                violations.append(Violation(
                    "VOLUME-FIELD-MISMATCH",
                    f"{name} 封卷条目数登记 {entry.count}，实测 {len(scanned)}"))
            if entry.size != sizes[name]:
                violations.append(Violation(
                    "VOLUME-FIELD-MISMATCH",
                    f"{name} 封卷字节登记 {entry.size}，实测 {sizes[name]}"))
        else:
            if entry.start != actual_min:
                violations.append(Violation(
                    "VOLUME-FIELD-MISMATCH",
                    f"{name} 开卷起始 § 登记 §{entry.start}，实测最小 §{actual_min}"))
            if not entry.status.strip():
                violations.append(Violation("VOLUME-FIELD-MISMATCH", f"{name} 状态列为空"))

    # 独立册不进入 § 卷集合，只与各卷共享实际字节检查。
    register = base / REGISTER_NAME
    if not register.is_file():
        violations.append(Violation("REGISTER-MISSING", f"缺少独立登记册 {REGISTER_NAME}"))
    else:
        sizes[REGISTER_NAME] = register.stat().st_size
        info.append(f"{REGISTER_NAME} 实测={sizes[REGISTER_NAME]} B [独立登记册]")

    for name, size in sorted(sizes.items()):
        if size >= HARD_LIMIT:
            violations.append(Violation(
                "VOLUME-TOO-LARGE",
                f"{name} 实测 {size} B ≥ 硬阈值 {HARD_LIMIT} B（1024 上限缓冲已破，必须先换卷）"))
        elif size >= SOFT_LIMIT:
            warnings.append(
                f"WARN 软阈值：{name} 实测 {size} B ≥ {SOFT_LIMIT} B，下一笔必须换卷（不红）")

    return violations, warnings, info


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "台账分卷机检：主标题唯一 / 索引覆盖 / 每卷字节阈值"
            "（契约见 docs/delivery/LEDGER-INDEX.md）"))
    parser.add_argument("--root", default=".", help="仓库根（默认为当前目录）")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"无法运行：{root} 不是目录", file=sys.stderr)
        return 2

    violations, warnings, info = check(root)
    print(f"卷校验 root={root}")
    for line in info:
        print(f"  {line}")
    for line in warnings:
        print(f"  {line}")
    for violation in violations:
        print(f"  {violation}")
    if violations:
        print(f"RESULT: FAIL（违反 {len(violations)} 项）")
        return 1
    print("RESULT: PASS（主标题唯一 / 索引覆盖 / 字节阈值均满足）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
