#!/usr/bin/env python3
"""check_duplicate_test_basenames.py —— 只读扫描 Service/tests 下 test_*.py 的 basename 重复。

为什么要有这个守卫：2026-11-28 出现两个 `test_quick_replies_422.py`（`validation/` 根目录一份、
`validation/quick_replies/` 一份），而且两边都没有 `__init__.py`。pytest 收集时同名模块互相覆盖，
`validation` 这一组**不存在「整目录跑一遍」的合法跑法**——只能按文件或子目录逐个跑，
而且整目录那次 rc=2 不能算通过。这类问题不会自己报错，只会让「跑了」和「没跑」混在一起。

判据：同一个 basename 在不同路径出现 ≥1 次（即总数 ≥2）就是重复。
脚本只读：不写文件、不改名、不 import 被测代码。

用法：
    python3 scripts/check_duplicate_test_basenames.py [--root <目录>] [--verbose]

退出码：0 无重复 / 1 有重复 / 2 要扫的目录不存在
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ROOT = REPO_ROOT / "Service" / "tests"


def scan(root: Path) -> dict[str, list[Path]]:
    groups: dict[str, list[Path]] = defaultdict(list)
    for path in root.rglob("test_*.py"):
        if path.is_file():
            groups[path.name].append(path)
    return groups


def is_package_dir(directory: Path) -> bool:
    """目录链上有没有 __init__.py：有的话同名模块不会相撞（各自是包内模块）。"""
    return (directory / "__init__.py").is_file()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="扫描 Service/tests 下 test_*.py 的 basename 重复")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help=f"扫描根目录（默认 {DEFAULT_ROOT}）")
    parser.add_argument("--verbose", action="store_true", help="同时打印全部文件数")
    args = parser.parse_args(argv)

    root: Path = args.root
    if not root.is_dir():
        print(f"NOT_RUN: 要扫的目录不存在：{root}", file=sys.stderr)
        return 2

    groups = scan(root)
    total_files = sum(len(v) for v in groups.values())
    dups = {name: paths for name, paths in groups.items() if len(paths) > 1}

    for name in sorted(dups):
        paths = sorted(dups[name])
        print(f"DUPLICATE_BASENAME: {name}  （{len(paths)} 处）")
        for path in paths:
            rel = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path
            # 两个目录都有 __init__.py 时，pytest 按包内模块收集，不会相撞；
            # 只要有一侧不是包，同名文件就可能互相覆盖。这里只做标注，不改判据。
            mark = "包" if is_package_dir(path.parent) else "非包"
            print(f"    {rel}  [{mark}]")

    print(f"SUMMARY: 扫描 {total_files} 个 test_*.py，重复 basename 组数 = {len(dups)}")
    if args.verbose:
        print(f"        （共 {len(groups)} 个不同 basename）")
    return 1 if dups else 0


if __name__ == "__main__":
    sys.exit(main())
