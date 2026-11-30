#!/usr/bin/env python3
"""合并前契约工件自洽检查：锁 / 手写件 / 生成物 / 平权常量 四者必须一致。

用法：python3 scripts/check-contract-artifacts.py <sha>

为什么要有这个脚本
------------------
2026-11-30 15:00 之前，`82f5606` 被合并守护以「有验收结论、超 10 分钟」直接合进 main：
它改了 `Service/contracts/openapi.lock.json`（operations 205 → 208），却没有
1) 重新生成 `packages/api-client/src/generated/schema.d.ts`；
2) 把 `test_handwritten_422_parity.py` 的两个封存常量从 205 跟到 208。
结果 main 当场 red，而提示词里的「先验收」没有机制保证——只有机械检查能保证。

所以这道检查读的是**候选提交自己的树**（不读工作树），在 merge 之前就能判死：
  A. 锁与手写件的 operation 集合相等（规范化 `/api/v1` 前缀与 `{param}` 名）；
  B. 手写件对锁的 422 覆盖等于「锁 422 集合 - 白名单」；
  C. 平权测试里的两个封存常量等于锁的真实计数；
  D. 生成物 schema.d.ts 的 path 集合等于锁的 path 集合；
  E. 手写件 `info.description` 的总数行与手写件真实计数一致（paths / operations /
     components.schemas 三个数）。2026-11-30：`82f5606` 加了三个端点却没改这行，
     A–D 全绿而 main 红了一小时——数字漂移只有这条查得出来。

退出码：0 自洽；1 不自洽（打印逐条差异）；2 用法/取文件失败。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

LOCK = "Service/contracts/openapi.lock.json"
HANDWRITTEN = "docs/api/OPENAPI-31.json"
GENERATED = "packages/api-client/src/generated/schema.d.ts"
PARITY = "Service/tests/integration/contracts/test_handwritten_422_parity.py"

METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}
_PATH_PARAM = re.compile(r"\{[^}]*\}")
_TOTAL_LINE = re.compile(r"端点总数：(\d+) 路径 / (\d+) 操作 / (\d+) schemas")
_DTS_PATH = re.compile(r'^    "([^"]+)":\s*\{', re.M)
_CONST_OPS = re.compile(r"assert len\(lock_ops\) == (\d+)")
_CONST_422 = re.compile(r"assert len\(lock_422\) == (\d+)")


def _show(sha: str, path: str) -> str:
    proc = subprocess.run(
        ["git", "show", f"{sha}:{path}"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise FileNotFoundError(f"{sha}:{path} 取不到：{proc.stderr.strip()[:200]}")
    return proc.stdout


def _normalize(path: str) -> str:
    stripped = path[len("/api/v1") :] if path.startswith("/api/v1") else path
    return _PATH_PARAM.sub("{}", stripped)


def _operations(document: dict) -> dict[tuple[str, str], dict]:
    operations: dict[tuple[str, str], dict] = {}
    for path, item in document.get("paths", {}).items():
        for method, operation in item.items():
            if method.lower() in METHODS:
                operations[(method.upper(), _normalize(path))] = operation
    return operations


def _has_422(operation: dict) -> bool:
    return "422" in (operation.get("responses") or {})


def _whitelist(test_source: str) -> set[tuple[str, str]]:
    """从测试文件里读 422 白名单，避免本脚本与测试各写一份。"""
    entries: set[tuple[str, str]] = set()
    block = re.search(r"_422_NOT_POSSIBLE[^=]*=\s*\{(.*?)\n\}", test_source, re.S)
    if not block:
        return entries
    for match in re.finditer(r"\(\s*\"([A-Z]+)\"\s*,\s*\"([^\"]+)\"\s*\)", block.group(1)):
        entries.add((match.group(1), _normalize(match.group(2))))
    return entries


def main() -> int:
    if len(sys.argv) != 2:
        print("用法：python3 scripts/check-contract-artifacts.py <sha>", file=sys.stderr)
        return 2
    sha = sys.argv[1]

    try:
        lock = json.loads(_show(sha, LOCK))
        handwritten = json.loads(_show(sha, HANDWRITTEN))
        generated = _show(sha, GENERATED)
        parity_source = _show(sha, PARITY)
    except FileNotFoundError as exc:
        print(f"CONTRACT_ARTIFACTS: ERROR {exc}", file=sys.stderr)
        return 2

    lock_ops = _operations(lock)
    hand_ops = _operations(handwritten)
    problems: list[str] = []

    only_lock = sorted(set(lock_ops) - set(hand_ops))
    only_hand = sorted(set(hand_ops) - set(lock_ops))
    if only_lock or only_hand:
        problems.append(f"A 锁与手写件 operation 集合不等：only_lock={only_lock} only_hand={only_hand}")

    lock_422 = {key for key, op in lock_ops.items() if _has_422(op)}
    hand_422 = {key for key, op in hand_ops.items() if _has_422(op)}
    expected_422 = lock_422 - _whitelist(parity_source)
    if hand_422 != expected_422:
        problems.append(
            "B 手写件 422 覆盖不符："
            f"missing_in_handwritten={sorted(expected_422 - hand_422)} "
            f"extra_in_handwritten={sorted(hand_422 - expected_422)}"
        )

    const_ops = _CONST_OPS.search(parity_source)
    const_422 = _CONST_422.search(parity_source)
    if not const_ops or not const_422:
        problems.append("C 平权测试里找不到 lock_ops/lock_422 的封存常量")
    else:
        if int(const_ops.group(1)) != len(lock_ops):
            problems.append(f"C 常量 lock_ops={const_ops.group(1)}，实际 {len(lock_ops)}")
        if int(const_422.group(1)) != len(lock_422):
            problems.append(f"C 常量 lock_422={const_422.group(1)}，实际 {len(lock_422)}")

    paths_block = re.search(
        r"export interface paths \{(.*?)\n\}", generated, re.S
    )
    dts_paths = set(_DTS_PATH.findall(paths_block.group(1))) if paths_block else set()
    lock_paths = set(lock.get("paths", {}))
    if dts_paths != lock_paths:
        problems.append(
            "D 生成物 schema.d.ts 与锁 path 集合不等："
            f"missing_in_generated={sorted(lock_paths - dts_paths)[:5]} "
            f"extra_in_generated={sorted(dts_paths - lock_paths)[:5]}"
        )

    hand_paths_count = len(handwritten.get("paths", {}))
    hand_schemas_count = len(
        (handwritten.get("components") or {}).get("schemas", {})
    )
    actual_total = (hand_paths_count, len(hand_ops), hand_schemas_count)
    total_line = _TOTAL_LINE.search(
        (handwritten.get("info") or {}).get("description") or ""
    )
    if not total_line:
        problems.append(
            "E 手写件 info.description 缺少总数行「端点总数：{paths} 路径 / {ops} 操作 / "
            f"{{schemas}} schemas」，实际为 {actual_total[0]} 路径 / "
            f"{actual_total[1]} 操作 / {actual_total[2]} schemas"
        )
    else:
        described = tuple(int(value) for value in total_line.groups())
        if described != actual_total:
            problems.append(
                "E 手写件 info.description 总数行与真实计数不符："
                f"描述={described[0]} 路径 / {described[1]} 操作 / {described[2]} schemas，"
                f"实际={actual_total[0]} 路径 / {actual_total[1]} 操作 / "
                f"{actual_total[2]} schemas"
            )

    summary = (
        f"lock_ops={len(lock_ops)} hand_ops={len(hand_ops)} "
        f"lock_422={len(lock_422)} hand_422={len(hand_422)} "
        f"dts_paths={len(dts_paths)} lock_paths={len(lock_paths)} "
        f"hand_paths={hand_paths_count} hand_schemas={hand_schemas_count}"
    )
    if problems:
        print(f"CONTRACT_ARTIFACTS: FAIL {sha}")
        print(f"  {summary}")
        for item in problems:
            print(f"  - {item}")
        return 1
    print(f"CONTRACT_ARTIFACTS: PASS {sha}")
    print(f"  {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
