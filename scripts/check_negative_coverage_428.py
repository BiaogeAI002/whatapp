#!/usr/bin/env python3
"""只读门禁：统计契约里声明 428 的 operation 有多少被测试行为断言覆盖。

用法：在仓库根执行
    TMPDIR=/var/tmp python3 scripts/check_negative_coverage_428.py
可加 --json 输出每个 operation 的归属用例 nodeid（用于「静态展开 vs junit
展开」逐项对照）。脚本只读 `Service/contracts/openapi.lock.json` 与
`Service/tests/`，不建库、不写文件、不联网。

判据（相对 v2 的一处补漏 + 一处收紧）：
1) 补漏：断言里的变量若来自本模块 helper 的返回值（helper 内部
   `return client.post(...)`），把该 helper 的 URL 归给这个变量；helper 的
   URL 段若来自参数，按调用点字面量代入，并按 `parametrize` 展开。
2) 收紧：断言必须绑定到承载该请求的变量（`X.status_code == 428` 的 X 必须
   源自某次请求调用或 helper 返回值），不再「函数里出现过 428 就给该函数
   所有 URL」——后者会多算（例：同函数里 PATCH 的断言蹭给 POST /assign）。

输出第 4 行 `428 <declared> <covered> <uncovered>` 为 428 口径的结论。

⚠ 口径警告（务必先读）：本脚本只有 **428 那一行**与门禁同口径；**401–422 五行
是「声明口径」**（契约里写了就算，大量来自 `AUTH_ERROR_RESPONSES` /
`ERROR_RESPONSES` / `PRECONDITION_RESPONSES` 的共享展开，不代表 handler 真能返回它）。
门禁的六行一律以 `scripts/check_negative_coverage_status.py`（可达口径）为准，
**两个脚本的 401–422 行不可互相核对**：同一棵树上本脚本会给出
`401 203/130/73`、`403 203/118/85`、`404 203/84/119`、`409 203/112/91`、
`422 205/55/150`，比门禁读数大出数倍——看到差异不是任何一方算错，是口径不同。
"""


import ast
import collections
import json
import os
import re
import sys
import warnings

warnings.filterwarnings("ignore", category=SyntaxWarning)

LOCK = "Service/contracts/openapi.lock.json"
TARGET = ("401", "403", "404", "409", "422", "428")
METHODS = {"get", "post", "put", "patch", "delete", "head"}

with open(LOCK, encoding="utf-8") as handle:
    lock = json.load(handle)


def lock_segments(path: str):
    return tuple("{param}" if s.startswith("{") else s for s in path.strip("/").split("/"))


ops = {}
for path, item in lock["paths"].items():
    for method, op in item.items():
        if method in METHODS:
            ops[(method, lock_segments(path))] = set(op.get("responses", {}))


def expr_segments(node, params=None):
    """把 URL 表达式拆成段：('lit', s) / ('param', name or None)。"""
    params = params or {}
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        raw = node.value.split("?")[0]
        return [("lit", s) for s in raw.strip("/").split("/")] if raw else []
    if isinstance(node, ast.JoinedStr):
        text = ""
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                text += value.value
            elif isinstance(value, ast.FormattedValue):
                name = value.value.id if isinstance(value.value, ast.Name) else None
                if name and name in params and isinstance(params[name], str):
                    text += params[name]
                else:
                    text += "\x00" + (name or "") + "\x00"
        out = []
        for seg in text.split("/"):
            if not seg:
                continue
            if "\x00" in seg:
                parts = seg.split("\x00")
                out.append(("param", parts[1] if len(parts) > 1 and parts[1] else None))
            else:
                out.append(("lit", seg))
        return out
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return expr_segments(node.left, params=params) + expr_segments(node.right, params=params)
    return []


def seg_match(test_segs, lock_segs):
    if len(test_segs) != len(lock_segs):
        return False
    for (kind, value), want in zip(test_segs, lock_segs):
        if want == "{param}":
            continue
        if kind != "lit" or value != want:
            return False
    return True


def url_binds(fn_node):
    binds = {}
    for node in ast.walk(fn_node):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if len(targets) != 1 or not isinstance(targets[0], ast.Name):
            continue
        segs = expr_segments(node.value)
        if segs and segs[0] == ("lit", "api") and segs[1:2] == [("lit", "v1")]:
            binds[targets[0].id] = segs
    return binds


def call_segments(call, fn_node, module_funcs, binds, depth):
    func = call.func
    if isinstance(func, ast.Attribute) and func.attr in METHODS and call.args:
        arg = call.args[0]
        if isinstance(arg, ast.Name) and arg.id in binds:
            return [binds[arg.id]]
        return [expr_segments(arg, params=bind_params(call, fn_node))]
    if isinstance(func, ast.Attribute) and func.attr == "request" and len(call.args) >= 2:
        arg = call.args[1]
        if isinstance(arg, ast.Name) and arg.id in binds:
            return [binds[arg.id]]
        return [expr_segments(arg)]
    if isinstance(func, ast.Name) and func.id in module_funcs:
        callee = module_funcs[func.id]
        params = bind_params(call, fn_node)
        return helper_returns(callee, module_funcs, params, depth + 1)
    return []


def bind_params(call, fn_node):
    """把调用点实参的字面量映射到被调函数的形参名。"""
    func = call.func
    if not isinstance(func, ast.Name):
        return {}
    callee = fn_node.get(func.id)
    if callee is None:
        return {}
    names = [a.arg for a in callee.args.args]
    out = {}
    for name, arg in zip(names, call.args):
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            out[name] = arg.value
    return out


def helper_returns(fn_node, module_funcs, params, depth=0):
    if depth > 4:
        return []
    binds = url_binds(fn_node)
    out = []
    for node in ast.walk(fn_node):
        if not isinstance(node, ast.Return) or node.value is None:
            continue
        value = node.value
        if isinstance(value, ast.Call):
            out.extend(call_segments(value, module_funcs, module_funcs, binds, depth))
        elif isinstance(value, ast.Name) and value.id in binds:
            segs = binds[value.id]
            out.append(subst(segs, params))
    return out


def subst(segs, params):
    out = []
    for kind, value in segs:
        if kind == "param" and value in params and isinstance(params[value], str):
            out.append(("lit", params[value]))
        else:
            out.append((kind, value))
    return out


def module_of(path):
    rel = os.path.relpath(path, "Service")
    return ".".join(rel[:-3].split(os.sep)) if rel.endswith(".py") else rel


def param_values(fn_node):
    """@pytest.mark.parametrize("name", ["a","b"]) 的字符串取值，用于代入 URL 段。"""
    out = {}
    for deco in getattr(fn_node, "decorator_list", []):
        if not (isinstance(deco, ast.Call) and isinstance(deco.func, ast.Attribute)):
            continue
        if deco.func.attr != "parametrize" or len(deco.args) < 2:
            continue
        names = deco.args[0]
        values = deco.args[1]
        if not (isinstance(names, ast.Constant) and isinstance(names.value, str)):
            continue
        if not isinstance(values, (ast.List, ast.Tuple)):
            continue
        vals = [
            el.value
            for el in values.elts
            if isinstance(el, ast.Constant) and isinstance(el.value, str)
        ]
        if vals:
            out[names.value] = vals
    return out


def expand_segs(segs, pvals):
    if not segs:
        return []
    results = [[]]
    for kind, value in segs:
        if kind == "param" and value in pvals:
            results = [r + [("lit", v)] for r in results for v in pvals[value]]
        else:
            results = [r + [(kind, value)] for r in results]
    return results


def attr_urls(node, var_urls, module_funcs, binds):
    """断言左侧表达式 -> 承载该请求的 URL 段列表。"""
    if isinstance(node, ast.Name):
        return var_urls.get(node.id, [])
    if isinstance(node, ast.Call):
        segs = call_segments(node, module_funcs, module_funcs, binds, 0)
        return [segs] if segs else []
    return []


cov = set()
attrib = collections.defaultdict(set)
scanned_funcs = 0
test_funcs = 0

for root, _, files in os.walk("Service/tests"):
    for name in files:
        if not name.endswith(".py"):
            continue
        path = os.path.join(root, name)
        try:
            tree = ast.parse(open(path, encoding="utf-8").read())
        except SyntaxError:
            continue
        module_funcs = {
            node.name: node
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        """先用整个模块的函数表解析 helper（helper 可引用后面的定义）。"""
        module = module_of(path)
        for fn in module_funcs.values():
            scanned_funcs += 1
            binds = url_binds(fn)
            var_urls = {}
            for node in ast.walk(fn):
                if isinstance(node, (ast.Assign, ast.AnnAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    if len(targets) != 1 or not isinstance(targets[0], ast.Name):
                        continue
                    if not isinstance(node.value, ast.Call):
                        continue
                    segs_list = call_segments(
                        node.value, module_funcs, module_funcs, binds, 0
                    )
                    if segs_list:
                        pvals = param_values(fn)
                        for one in segs_list:
                            var_urls.setdefault(targets[0].id, []).extend(
                                expand_segs(one, pvals)
                            )
                    else:
                        segs = expr_segments(node.value)
                        if segs and segs[0] == ("lit", "api"):
                            var_urls.setdefault(targets[0].id, []).append(segs)
            found = set()

            def mark(segs_list, status):
                for segs in segs_list:
                    if not isinstance(segs, (list, tuple)) or not segs:
                        continue
                    if not all(isinstance(x, tuple) and len(x) == 2 for x in segs):
                        continue
                    for (method, lock_segs), codes in ops.items():
                        if status in codes and seg_match(list(segs), lock_segs):
                            found.add((method, lock_segs, status))

            for node in ast.walk(fn):
                if not isinstance(node, ast.Compare):
                    continue
                left = node.left
                if isinstance(left, ast.Tuple):
                    right = node.comparators[0]
                    if isinstance(right, ast.Tuple):
                        for litem, ritem in zip(left.elts, right.elts):
                            if (
                                isinstance(litem, ast.Attribute)
                                and litem.attr == "status_code"
                                and isinstance(ritem, ast.Constant)
                                and isinstance(ritem.value, int)
                            ):
                                mark(attr_urls(litem.value, var_urls, module_funcs, binds), str(ritem.value))
                elif (
                    isinstance(left, ast.Attribute)
                    and left.attr == "status_code"
                    and isinstance(node.comparators[0], ast.Constant)
                    and isinstance(node.comparators[0].value, int)
                ):
                    mark(
                        attr_urls(left.value, var_urls, module_funcs, binds),
                        str(node.comparators[0].value),
                    )
            if fn.name.startswith("test_"):
                test_funcs += 1
                node_id = f"{module}::{fn.name}"
                for key in found:
                    attrib[key].add(node_id)
            cov |= found

print(f"main_ops={len(ops)} scanned_funcs={scanned_funcs} test_funcs={test_funcs}")
print("status declared covered uncovered")
for status in TARGET:
    declared = [k for k, v in ops.items() if status in v]
    covered = [k for k in declared if (k[0], k[1], status) in cov]
    print(f"  {status} {len(declared):4d} {len(covered):4d} {len(declared)-len(covered):4d}")
uncovered = [
    (k[0], k[1])
    for k in ops
    if "428" in ops[k] and (k[0], k[1], "428") not in cov
]
print("\n428 uncovered =", len(uncovered))
for method, segs in uncovered:
    print("  MISSING", method.upper(), "/" + "/".join(segs))

if "--json" in sys.argv:
    payload = {
        f"{m.upper()} /{'/'.join(segs)}": sorted(attrib[(m, segs, "428")])
        for (m, segs, s) in attrib
        if s == "428"
    }
    print(json.dumps(payload, ensure_ascii=False, indent=1))
