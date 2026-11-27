#!/usr/bin/env python3
"""422「请求形状」负向用例生成器：读扫描器 `--json` 的缺口 + OpenAPI 锁工件。

只做一件事：对每个被扫描器判定为「422 可达但未覆盖」的 operation，从
`Service/contracts/openapi.lock.json` 里推出**一个最小非法请求形状**，输出成表。
它不写测试、不改产品代码、不猜路径——推不出形状的 op 一律标成
`no_constructible_shape`，由人判「不可达」或手工补，不允许硬造。

**只读保证**：本脚本只读 `--scan-json` 与 lock 工件，只写显式给出的 `--out`/`--md`
（两者都没有默认值），且拒绝写入仓库内路径；不建库、不联网、不调用子进程。默认只往
stdout 打 JSON。

用法（仓库根）：

    TMPDIR=/var/tmp python3 scripts/gen_validation_422_cases.py \
        --scan-json /path/to/scan.json --out /path/to/cases.json --status 422

`--scan-json` 是扫描器 `--json` 的输出文件。注意扫描器把 JSON **追加在人类可读
输出之后**，所以本脚本自己从最后一个 `\n{\n` 处切（v6 之前的行为），也接受纯
JSON 文件。`--json-only` 版扫描器落地后可去掉这段容错。

语义边界（重要，别当 bug 报）：

* 形状来自锁工件的 `required`/`minimum`/`maximum`/`minLength`/`maxLength`/`enum`
  与 `format: uuid` 的路径参数；锁里没有约束的字段**不生成**用例，因为那里 422
  可能确实不可达（例如纯 `str` 路径参数不做类型校验）。
* 一个 op 可能产出多条候选（缺必填 / 多余字段 / 越界），去重后逐条列出；用例里
  只挑一条最稳的即可，`kind` 已按稳定性排序（`missing_required` → `unknown_field`
  → `out_of_range` → `bad_path_param`）。
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from typing import Any

REPO = pathlib.Path(__file__).resolve().parent.parent
LOCK_PATH = REPO / "Service" / "contracts" / "openapi.lock.json"

KIND_ORDER = {
    "missing_required": 0,
    "unknown_field": 1,
    "out_of_range": 2,
    "bad_path_param": 3,
}

SAMPLE_BY_TYPE: dict[str, Any] = {
    "string": "x",
    "integer": 1,
    "number": 1.0,
    "boolean": True,
    "array": [],
    "object": {},
}


def load_scan(path: pathlib.Path) -> dict[str, Any]:
    """读扫描器输出；兼容「人类可读输出 + 追加 JSON」和纯 JSON 两种形态。"""
    text = path.read_text(encoding="utf-8")
    stripped = text.lstrip()
    if stripped.startswith("{"):
        return json.loads(stripped)
    marker = "\n{\n"
    index = text.rfind(marker)
    if index < 0:
        raise SystemExit(f"{path}: 找不到追加的 JSON（既不是纯 JSON 也没有 '\\n{{\\n'）")
    return json.loads(text[index:])


def resolve(node: Any, doc: dict[str, Any], depth: int = 0) -> dict[str, Any]:
    """展开 $ref；`allOf` 做浅合并（properties/required 取并集）。"""
    if depth > 8 or not isinstance(node, dict):
        return {}
    if "$ref" in node:
        ref = str(node["$ref"])
        if not ref.startswith("#/"):
            return {}
        target: Any = doc
        for part in ref[2:].split("/"):
            if not isinstance(target, dict) or part not in target:
                return {}
            target = target[part]
        return resolve(target, doc, depth + 1)
    merged: dict[str, Any] = {k: v for k, v in node.items() if k != "allOf"}
    for index, sub in enumerate(node.get("allOf") or []):
        part = resolve(sub, doc, depth + 1)
        if not part:
            continue
        props = dict(merged.get("properties") or {})
        props.update(part.get("properties") or {})
        if props:
            merged["properties"] = props
        required = list(merged.get("required") or [])
        for name in part.get("required") or []:
            if name not in required:
                required.append(name)
        if required:
            merged["required"] = required
        for key in ("type", "additionalProperties", "minProperties"):
            if key in part and key not in merged:
                merged[key] = part[key]
        # allOf 里的 $ref 展开后可能还带一层 allOf；保持递归即可。
        if part.get("allOf"):
            merged.setdefault("allOf", []).extend(part["allOf"])
        _ = index
    return merged


def sample_for(schema: dict[str, Any], doc: dict[str, Any]) -> Any:
    """给必填字段造一个**最小合法**样本，只为拼出可提交的请求体。"""
    resolved = resolve(schema, doc)
    format_ = resolved.get("format")
    type_ = resolved.get("type")
    if type_ is None:
        if "properties" in resolved:
            type_ = "object"
        elif "enum" in resolved:
            type_ = "string"
    if format_ == "uuid":
        return "00000000-0000-4000-8000-000000000000"
    if type_ == "string":
        length = max(int(resolved.get("minLength") or 1), 1)
        return "x" * length
    if type_ == "integer":
        low = int(resolved.get("minimum") or 1)
        return low
    if type_ == "number":
        return float(resolved.get("minimum") or 1)
    if type_ == "boolean":
        return True
    if type_ == "array":
        items = resolve(resolved.get("items") or {}, doc)
        count = max(int(resolved.get("minItems") or 0), 0)
        return [sample_for(items, doc) for _ in range(count)]
    if type_ == "object":
        required = resolved.get("required") or []
        props = resolved.get("properties") or {}
        return {name: sample_for(props.get(name, {}), doc) for name in required}
    return "x"


def minimal_valid_body(operation: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any] | None:
    body = operation.get("requestBody")
    if not isinstance(body, dict):
        return None
    if body.get("required") is False:
        return None
    content = body.get("content") or {}
    media = content.get("application/json") or next(iter(content.values()), None)
    if not isinstance(media, dict):
        return None
    schema = resolve(media.get("schema") or {}, doc)
    if not schema:
        return None
    required = list(schema.get("required") or [])
    props = schema.get("properties") or {}
    return {name: sample_for(props.get(name, {}), doc) for name in required}


def body_proposals(
    operation: dict[str, Any], doc: dict[str, Any]
) -> list[dict[str, Any]]:
    body = operation.get("requestBody")
    if not isinstance(body, dict) or body.get("required") is False:
        return []
    content = body.get("content") or {}
    media = content.get("application/json") or next(iter(content.values()), None)
    if not isinstance(media, dict):
        return []
    schema = resolve(media.get("schema") or {}, doc)
    if not schema:
        return []
    required = list(schema.get("required") or [])
    out: list[dict[str, Any]] = []
    baseline = minimal_valid_body(operation, doc) or {}
    for name in required:
        payload = dict(baseline)
        payload.pop(name, None)
        out.append(
            {
                "kind": "missing_required",
                "detail": f"去掉必填字段 {name}",
                "payload": payload,
            }
        )
    # oneOf/anyOf 这类「互斥必填」形状：全缺或全给都能踩到 422，但锁工件里没有
    # 顶层 `required`，单看 required 会漏掉（EnrollmentStartRequest 就是这种）。
    variants = schema.get("oneOf") or schema.get("anyOf") or []
    combo_required: list[set[str]] = []
    for variant in variants:
        resolved_variant = resolve(variant, doc)
        names = set(resolved_variant.get("required") or [])
        if names:
            combo_required.append(names)
    if combo_required:
        every = set(baseline)
        for names in combo_required:
            for name in names:
                if name not in every:
                    payload = dict(baseline)
                    payload[name] = sample_for(
                        (schema.get("properties") or {}).get(name, {}), doc
                    )
                    every = set(payload)
                    out.append(
                        {
                            "kind": "missing_required",
                            "detail": f"互斥必填组合里缺 {name}",
                            "payload": payload,
                        }
                    )
        out.append(
            {
                "kind": "missing_required",
                "detail": "互斥必填组合全部缺失（oneOf/anyOf 全不满足）",
                "payload": dict(baseline),
            }
        )
    extra_allowed = schema.get("additionalProperties")
    if required and extra_allowed is not True:
        payload = dict(baseline)
        payload["__unexpected_field__"] = "x"
        out.append(
            {
                "kind": "unknown_field",
                "detail": "带一个 schema 未声明的字段（additionalProperties 未放行）",
                "payload": payload,
            }
        )
    return out


def param_proposals(operation: dict[str, Any], doc: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for raw in operation.get("parameters") or []:
        param = resolve(raw, doc)
        if not param:
            continue
        name = param.get("name")
        where = param.get("in")
        if not name or where not in {"query", "path"}:
            continue
        schema = resolve(param.get("schema") or {}, doc)
        candidates: list[tuple[str, Any]] = []
        if "maximum" in schema:
            candidates.append(("越上界", int(schema["maximum"]) + 1))
        if "minimum" in schema:
            candidates.append(("越下界", int(schema["minimum"]) - 1))
        if "maxLength" in schema:
            candidates.append(
                ("超长", "x" * (int(schema["maxLength"]) + 1))
            )
        if "minLength" in schema and int(schema["minLength"]) > 1:
            candidates.append(
                ("过短", "x" * (int(schema["minLength"]) - 1))
            )
        if schema.get("enum"):
            candidates.append(("非法枚举值", "__unexpected_enum_value__"))
        if where == "path" and (schema.get("format") == "uuid"):
            candidates.append(("非法路径参数", "not-a-uuid"))
        if where == "path" and schema.get("type") == "integer":
            if "maximum" in schema:
                candidates.append(("越上界", int(schema["maximum"]) + 1))
            if "minimum" in schema:
                candidates.append(("越下界", int(schema["minimum"]) - 1))
            if "minimum" not in schema and "maximum" not in schema:
                candidates.append(("非数值", "not-an-integer"))
        for label, value in candidates:
            if where == "path":
                out.append(
                    {
                        "kind": "bad_path_param",
                        "detail": f"路径参数 {name} {label}：{value!r}",
                        "path_param": {name: value},
                    }
                )
            else:
                out.append(
                    {
                        "kind": "out_of_range",
                        "detail": f"查询参数 {name} {label}：{value!r}",
                        "query_param": {name: value},
                    }
                )
        # 必填查询参数缺失也算一种形状，但只对 required 的 query 生效。
        if where == "query" and param.get("required") is True:
            out.append(
                {
                    "kind": "missing_required",
                    "detail": f"缺少必填查询参数 {name}",
                    "drop_query_param": name,
                }
            )
    return out


def module_of(path: str) -> str:
    parts = [p for p in path.split("/") if p]
    # /api/v1/<module>/...
    return parts[2] if len(parts) >= 3 else "?"


def shape_of(path: str) -> str:
    """把 `{任何名字}` 归一成 `{}`：扫描器打 `{param}`，锁工件打真实参数名。"""
    parts = []
    for part in path.split("/"):
        parts.append("{}" if part.startswith("{") and part.endswith("}") else part)
    return "/".join(parts)


def index_paths(paths: dict[str, Any]) -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    for lock_path in paths:
        index.setdefault(shape_of(lock_path), []).append(lock_path)
    return index


def find_operation(
    method: str,
    path: str,
    paths: dict[str, Any],
    index: dict[str, list[str]],
) -> tuple[dict[str, Any] | None, str]:
    """先按原样找，再按 `{}` 形状找；同名形状多于一个时判歧义，不猜。"""
    operation = (paths.get(path) or {}).get(method.lower())
    if isinstance(operation, dict):
        return operation, ""
    hits = index.get(shape_of(path)) or []
    if not hits:
        return None, "锁工件里找不到该 method+path"
    if len(hits) > 1:
        return None, f"锁工件里同形状路径有 {len(hits)} 个，歧义：{hits}"
    operation = (paths[hits[0]] or {}).get(method.lower())
    if not isinstance(operation, dict):
        return None, f"锁工件路径 {hits[0]} 上没有 {method} 方法"
    return operation, ""


def proposals(operation: dict[str, Any], doc: dict[str, Any]) -> list[dict[str, Any]]:
    merged = body_proposals(operation, doc) + param_proposals(operation, doc)
    merged.sort(key=lambda item: KIND_ORDER.get(item["kind"], 99))
    return merged


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scan-json", required=True, type=pathlib.Path)
    parser.add_argument("--lock", default=LOCK_PATH, type=pathlib.Path)
    parser.add_argument("--status", default="422", choices=["401", "403", "404", "409", "422", "428"])
    parser.add_argument(
        "--modules",
        default="",
        help="逗号分隔的模块前缀过滤，例如 connections,auth；空=全部",
    )
    parser.add_argument("--out", type=pathlib.Path, help="把结果 JSON 写到该文件（默认 stdout）")
    parser.add_argument("--md", type=pathlib.Path, help="额外写一份 markdown 表")
    args = parser.parse_args(argv)

    for label, target in (("--out", args.out), ("--md", args.md)):
        if target is None:
            continue
        resolved = target.resolve()
        if resolved == REPO or REPO in resolved.parents:
            raise SystemExit(
                f"{label} 指向仓库内路径（{resolved}）：本脚本不允许写仓库，改用 /var/tmp 下的路径"
            )

    doc = json.loads(args.lock.read_text(encoding="utf-8"))
    scan = load_scan(args.scan_json)
    bucket = scan.get(args.status)
    if not isinstance(bucket, dict):
        raise SystemExit(f"扫描器 JSON 里没有 {args.status} 段：{sorted(scan)}")
    missing = list(bucket.get("missing") or [])
    paths = doc.get("paths") or {}
    index = index_paths(paths)
    wanted = [m.strip() for m in args.modules.split(",") if m.strip()]

    rows: list[dict[str, Any]] = []
    unresolved: list[str] = []
    for entry in missing:
        method, _, path = entry.partition(" ")
        module = module_of(path)
        if wanted and module not in wanted:
            continue
        operation, why = find_operation(method, path, paths, index)
        if operation is None:
            unresolved.append(f"{entry}  [{why}]")
            continue
        candidates = proposals(operation, doc)
        if not candidates:
            unresolved.append(entry)
            continue
        for candidate in candidates:
            rows.append(
                {
                    "module": module,
                    "op": entry,
                    "method": method,
                    "path": path,
                    "kind": candidate["kind"],
                    "detail": candidate["detail"],
                    **{k: v for k, v in candidate.items() if k in {"payload", "query_param", "path_param", "drop_query_param"}},
                }
            )

    result = {
        "status": args.status,
        "lock": str(args.lock.relative_to(REPO)) if args.lock.is_absolute() else str(args.lock),
        "modules": wanted or "all",
        "missing_total": len(missing),
        "ops_selected": len({row["op"] for row in rows}),
        "ops_without_shape": unresolved,
        "rows": rows,
    }
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)

    if args.md:
        lines = [
            "| 模块 | operation | 形状 | 说明 |",
            "| --- | --- | --- | --- |",
        ]
        for row in rows:
            lines.append(
                f"| {row['module']} | `{row['method']} {row['path']}` | {row['kind']} | {row['detail']} |"
            )
        if unresolved:
            lines += ["", "**推不出形状（需人工判可达/不可达）**：", ""]
            lines += [f"- `{item}`" for item in unresolved]
        args.md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(
        f"[gen422] status={args.status} missing_total={len(missing)} "
        f"ops_with_shape={result['ops_selected']} rows={len(rows)} "
        f"ops_without_shape={len(unresolved)}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
