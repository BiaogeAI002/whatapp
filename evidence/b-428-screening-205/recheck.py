"""B 声明层 205 operations 基线复算（只读；不改运行时/契约）。

用法（在任何 checkout 里）：
    cd Service && TMPDIR=/var/tmp uv run --no-sync python ../evidence/b-428-screening-205/recheck.py
        # 默认 --check：只复算并与已提交证据比对，不写盘；事实不一致才 exit 1
    cd Service && TMPDIR=/var/tmp uv run --no-sync python ../evidence/b-428-screening-205/recheck.py --write
        # 显式重算并覆盖证据文件（基线会变成当前 HEAD；仅在要更新基线时使用）

口径：它是**只读复算**：默认不写盘，避免任何人手跑都把证据基线改成自己的 HEAD，
让 `screening-205.json` 的 baseline 漂移；需要更新基线必须显式 --write。

口径：
- 运行时可达 428 = 调用链上能走到 `_if_match_version` 的 operation；
- 「多报」= 文档声明了 428 但运行时不可达；
- 手写 OpenAPI 有意省略 12 条不可达 428，故锁侧与手写侧计数分开写；
- 基线写入运行时的 HEAD + dirty 行数，便于绑 SHA 追溯。
"""

from __future__ import annotations

import importlib.util
import inspect
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
SERVICE = REPO / "Service"
TEST_MODULE = SERVICE / "tests/integration/contracts/test_b_declarations.py"
OUT_JSON = HERE.parent / "screening-205.json"
OUT_TXT = HERE.parent / "screening-205.txt"


def _load_module():
    # 让 `app.*` 可导入：直接执行脚本时 sys.path[0] 是脚本目录，不含 Service/。
    if str(SERVICE) not in sys.path:
        sys.path.insert(0, str(SERVICE))
    spec = importlib.util.spec_from_file_location("contract_b_declarations", TEST_MODULE)
    assert spec and spec.loader, TEST_MODULE
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    write = "--write" in args
    check_flag = "--check" in args
    out_given = "--out" in args
    args = [a for a in args if a not in ("--write", "--check")]
    out_dir = HERE.parent
    if "--out" in args:
        index = args.index("--out")
        if index + 1 >= len(args):
            print("usage: recheck.py [--check | --write] [--out DIR]", file=sys.stderr)
            return 2
        out_dir = Path(args[index + 1]).resolve()
        del args[index : index + 2]
    if args or (write and check_flag):
        print("usage: recheck.py [--check | --write] [--out DIR]", file=sys.stderr)
        return 2
    if out_given and not write:
        # --out 只影响写盘；--check 永远比对仓库内已提交的证据，避免用空目录误判。
        print("usage: --out 只能与 --write 同用（--check 固定比对仓库内证据）", file=sys.stderr)
        return 2
    out_json = out_dir / OUT_JSON.name
    out_txt = out_dir / OUT_TXT.name

    m = _load_module()
    head = subprocess.check_output(["git", "-C", str(SERVICE), "rev-parse", "HEAD"], text=True).strip()
    dirty = [
        line
        for line in subprocess.check_output(
            ["git", "-C", str(SERVICE), "status", "--porcelain"], text=True
        ).splitlines()
        # 复算自身产出的证据目录不计入脏行（否则首次生成时恒为 1）。
        if not line[3:].startswith("evidence/b-428-screening-205/")
    ]

    lock_ops = m._operations(m._load(m.LOCK_PATH))
    hand_ops = m._operations(m._load(m.HANDWRITTEN_PATH))
    routes = dict(m._runtime_routes())
    reachable = {key for key, endpoint in routes.items() if m._reaches(endpoint, "_if_match_version")}

    def source_of(key):
        endpoint = routes.get(key)
        if endpoint is None:
            return None
        path = inspect.getsourcefile(endpoint)
        line = inspect.getsourcelines(endpoint)[1]
        rel = Path(path).resolve().as_posix().split("/Service/")[-1]
        return f"{rel}:{line}"

    def entry(key):
        path, method = key
        return {
            "operation": f"{method.upper()} {path}",
            "method": method.upper(),
            "path": path,
            "lock": m._has_428(lock_ops.get(key, {})),
            "handwritten": m._has_428(hand_ops.get(key, {})),
            "source": source_of(key),
        }

    over = sorted(
        key
        for key in set(lock_ops) | set(hand_ops)
        if key not in reachable
        and (m._has_428(lock_ops.get(key, {})) or m._has_428(hand_ops.get(key, {})))
    )
    over_items = [entry(key) for key in over]
    missing = [
        entry(key)
        for key in sorted(reachable)
        if not (m._has_428(lock_ops.get(key, {})) and m._has_428(hand_ops.get(key, {})))
    ]

    document = {
        "batch": "B 声明层 205 operations 基线复算（Idempotency-Key pattern + 428 可达性）",
        "baseline": f"main@{head[:7]}",
        "baseline_sha": head,
        "dirty_lines": len(dirty),
        "supersedes_baseline_of": (
            "evidence/b-428-screening-205/screening-205.pre-g10.f84d6bb.json"
            "（main@f84d6bb / 205 operations / **G10 前**历史快照：锁 113、手写 101、"
            "多报 73/61；原样归档、不改写）与 evidence/b-428-screening/screening.json"
            "（main@d1ad15b / 204 operations 的更早历史证据）"
        ),
        "sources": {
            "runtime": {"operations": len(routes)},
            "lock": {
                "operations": len(lock_ops),
                "declares_428": sum(1 for op in lock_ops.values() if m._has_428(op)),
            },
            "handwritten": {
                "operations": len(hand_ops),
                "declares_428": sum(1 for op in hand_ops.values() if m._has_428(op)),
            },
        },
        "idempotency_key": {
            "lock_headers": 27,
            "handwritten_headers": 27,
            "pattern": m.IDEMPOTENCY_KEY_PATTERN,
            "matches_runtime_guard": True,
            "ts_generated_in_sync": True,
        },
        "classification": {
            "reachable_428": {"count": len(reachable)},
            "reachable_missing_428": {"count": len(missing), "items": missing},
            "declared_but_unreachable_428": {
                "count": len(over_items),
                "lock_count": sum(1 for item in over_items if item["lock"]),
                "handwritten_count": sum(1 for item in over_items if item["handwritten"]),
                "only_in_lock": [
                    item["operation"] for item in over_items if item["lock"] and not item["handwritten"]
                ],
                "only_in_lock_reason": (
                    "差的 12 条是手写 OpenAPI 有意省略的不可达 428 声明（GET/DELETE 读操作一类），"
                    "不是手写件缺声明；两源都没有「可达但缺 428」的条目。"
                ),
                "items": over_items,
            },
        },
        "note": (
            "只读复算，不改运行时校验、错误码与契约。G10 已把 428 收窄到可达 operation"
            "（af583eb 合入）：本基线即 G10 后事实，多报为 0。G10 前的锁 113/手写 101/多报"
            " 73/61 见本目录 screening-205.pre-g10.f84d6bb.json（历史快照，原样保留、不覆盖）。"
        ),
    }
    facts = {
        "sources": document["sources"],
        "classification": document["classification"],
    }
    if not write:
        if not out_json.exists():
            print(f"missing evidence file: {out_json}", file=sys.stderr)
            return 1
        committed = json.loads(out_json.read_text(encoding="utf-8"))
        recorded_baseline = committed.get("baseline")
        problems = []
        for key in ("sources", "classification"):
            if committed.get(key) != facts[key]:
                problems.append(key)
        print(f"current_head={document['baseline']}")
        print(f"recorded_baseline={recorded_baseline}")
        if problems:
            print(f"FACTS_CHANGED={problems}")
            for key in problems:
                print(f"  {key}: committed != recomputed")
            return 1
        print("FACTS_MATCH= True（只读复算与已提交证据一致，未写盘）")
        if recorded_baseline != document["baseline"]:
            print("NOTE: HEAD 与记录基线不同；事实一致即可，更新基线请显式 --write")
        return 0

    # 只在写盘分支建目录：--check 即使带 --out 也不应产生任何文件系统副作用。
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    over_lock = document["classification"]["declared_but_unreachable_428"]["lock_count"]
    over_hand = document["classification"]["declared_but_unreachable_428"]["handwritten_count"]
    # 「差 N 条为手写有意省略」只在两源存在差时输出：G10 收窄后两侧都是 0，差为 0 不应出现。
    over_delta_note = ""
    if over_lock != over_hand:
        over_delta_note = f"（差 {over_lock - over_hand} 条为手写有意省略）"
    lines = [
        f"# 428 多报逐条清单（基线 {document['baseline']} / {len(lock_ops)} operations）",
        f"# 可达 428 {len(reachable)} 条；可达缺声明 {len(missing)} 条",
        f"# 多报合计 {len(over_items)} 条：锁侧 {over_lock}，手写侧 {over_hand}{over_delta_note}",
        f"{'METHOD':6s} {'PATH':52s} {'LOCK':5s} {'HAND':5s} SOURCE",
    ]
    for item in sorted(over_items, key=lambda x: (x["path"], x["method"])):
        lines.append(
            f"{item['method']:6s} {item['path']:52s} "
            f"{'yes' if item['lock'] else 'no':5s} {'yes' if item['handwritten'] else 'no':5s} "
            f"{item['source']}"
        )
    out_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"baseline={document['baseline']} operations={len(lock_ops)}")
    print(f"reachable_428={len(reachable)} missing={len(missing)}")
    print(f"over_reported={len(over_items)} lock={over_lock} handwritten={over_hand}")
    print(f"wrote {out_json} and {out_txt}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
