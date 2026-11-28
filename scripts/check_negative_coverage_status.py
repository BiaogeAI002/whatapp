#!/usr/bin/env python3
"""只读门禁：五种错误状态码的「可达基数」与「已覆盖」缺口。

与 `check_negative_coverage_428.py` 的区别：428 那行是**可达口径**（每个声明
428 的 operation 都能在代码里找到 throw/返回点）；401/403/404/409/422 这五行
过去用的是**声明口径**——契约里写了就算，其中大量来自共享 `AUTH_ERROR_RESPONSES`
/`ERROR_RESPONSES`/`PRECONDITION_RESPONSES` 的展开，并不代表该 handler 真能返回它。
本脚本把分母换成可达口径，并给出三数：`reachable / covered / gap`。

可达的判据（全部落在 `Service/app` 的代码上，不靠"声明里有"）：
  * 字面量：handler 及其可解析被调方里 `ServiceError(..., status_code=N)` /
    `HTTPException(status_code=N)` / `Response(status_code=N)`。递归时切到被调方
    自己的模块上下文，跨包 raise 与再导出 facade 都能跟（v9）；**依赖也算入口**：
    decorator `dependencies=[Depends(x)/Security(x)]` 与形参上的
    `Annotated[T, Depends(x)]` / `= Depends(x)` 都会解析并递归（v10），
    签名依赖自身的嵌套依赖同样递归。
    残留低估只剩「security scheme 自动 401」一类——本仓四个 scheme
    （`M_SESSION`/`P_SESSION`/`S_SESSION`/`K_API_KEY`）全是 `auto_error=False`，不自己抛；
  * 守卫：调用 `_actor`/`_guard`/`_require_*` 等认证入口 → 401；调用
    `check_csrf` / `_require_permission` / `_guard` → 403；调用
    `_if_match_version` → 428（缺头）与 400（非法头）；
  * 422：FastAPI 请求校验。仅当 handler 有受约束的参数（UUID/int/枚举、
    `Query(...)` 或 `Annotated[T, Query(...)]` 带 ge/le/min_length 等）或 Pydantic
    请求体时才算可达；纯 `str` 路径参数不算——那种类型不校验，进不到 422。
`M_SESSION` 本身是 `APIKeyCookie(auto_error=False)`，它**不会**自己抛 401，
所以不按依赖名给 401，必须看 handler 里是否真调了 `_actor`/`_guard`。

v10：依赖入口补全——签名上的 `Depends/Security`（default 与 `Annotated` 元数据）计入可达，
    decorator 依赖支持 `Security` 且跨包解析；路由挂载前缀改从 `app/main.py` 的
    `include_router(..., prefix=...)` 推导，`/health`、`/version` 不再被硬拼成 `/api/v1/...`。
v11：三栏口径。有效分母 = hard + qualified，excluded 不入门禁：
    · hard    = 可达集里没有经过兜底 helper（`IntegrityError -> ServiceError` 的包装，
                判据是「返回 ServiceError 且形参带 IntegrityError 注解」，不看函数名）的格子；
    · excluded= 只靠兜底 helper 才可达的格子（不写用例、不进门禁）；
    · qualified = 人工认定的防御分支，清单在 `docs/quality/negative-coverage-qualified.json`
                （method/path/status/reason/evidence/review_date/reviewer/ledger_ref/
                recheck_days；代码里不写声明表，qualify 只读这个数据文件）。
    fail-closed：清单缺失/不可解析/字段不全/重复/method·path 形状不对/复查过期/
    evidence 行号越界/op 不在 lock/已不在可达集/与 excluded 冲突，一律打印
    QUALIFIED-INVALID 并以 **exit 2** 退出，防改名后静默漂移；`entries: []` 是合法状态，
    正常退出且必须显式打印一行 `qualified=0`（既不当错误，也不静默）。
    同时修 `_universe_for`：本模块 def 优先于同目录同名 sibling（`setdefault`），
    归因行号不再串到别的模块（计数不变，来源集合变）。

v8：`+` 拼接任一侧解析为空即整条不记（防「只剩左半」的错绑）；只有能从 test_ 函数直接追到的
    同文件 helper 断言才计入 covered（死 helper 不算）。
v7：**字面优先**——请求路径若正好等于某条 lock 字面路径，只能记给该字面 op，不被参数路由借走；
v6：覆盖匹配把**请求方法**一起比（此前只比路径段，会把 GET 断言记成同路径 POST 的覆盖）；
    `--json` 对六个状态码都输出 `missing`（缺口 op）与 `covered_by`（op -> 测试 nodeid 归属）。

用法（仓库根）：
    TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py [--json]
第 1 行表头，其后每行 `status reachable covered gap`；428 行必须仍是
`40 40 0`（回归校验，口径不许被这次改动改坏）。
"""


import ast
import collections
import datetime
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

# v7：lock 里不含路径参数的整条路径（字面路由）。字面请求只认字面 op，参数路由不得借用。
LITERAL_PATHS = {segs for (method, segs) in ops if "{param}" not in segs}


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
        text = text.split("?")[0]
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
        # v8：任一侧解析为空就整条返回空。否则 "/api/v1/roles/" + str(x) 会退化成只剩左半，
        # 与字面路由逐段相等而**错绑**（目标 op 没记上、还倒贴一格给别的 op）。
        left = expr_segments(node.left, params=params)
        right = expr_segments(node.right, params=params)
        if not left or not right:
            return []
        return left + right
    return []


def seg_match(test_segs, lock_segs, literal_paths=None):
    if len(test_segs) != len(lock_segs):
        return False
    # v7 字面优先：请求段全是字面、且整条路径正好是某条 lock 字面路径时，只许记给那条字面 op，
    # 不允许被同形状的参数路由（{param}）借走计数（例如 /announcements/organizations 不能算
    # GET /announcements/{param} 的覆盖）。请求段含参数占位时仍按参数路由正常匹配。
    if literal_paths and all(kind == "lit" for kind, _ in test_segs):
        literal = tuple(value for _, value in test_segs)
        if literal in literal_paths:
            return tuple(lock_segs) == literal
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


def _request_method(call):
    """`.request(方法, url, …)` 的方法字面量；非字面量返回 None（不做方法绑定）。"""
    if not call.args:
        return None
    arg = call.args[0]
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return arg.value.lower()
    return None


def call_segments(call, fn_node, module_funcs, binds, depth):
    """请求调用 -> [(方法或 None, URL 段列表), …]；方法参与覆盖匹配（v6）。"""
    func = call.func
    if isinstance(func, ast.Attribute) and func.attr in METHODS and call.args:
        arg = call.args[0]
        if isinstance(arg, ast.Name) and arg.id in binds:
            return [(func.attr, binds[arg.id])]
        return [(func.attr, expr_segments(arg, params=bind_params(call, fn_node)))]
    if isinstance(func, ast.Attribute) and func.attr == "request" and len(call.args) >= 2:
        arg = call.args[1]
        method = _request_method(call)
        if isinstance(arg, ast.Name) and arg.id in binds:
            return [(method, binds[arg.id])]
        return [(method, expr_segments(arg))]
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
            out.append((None, subst(segs, params)))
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


def expand_match(match, pvals):
    """(方法, 段列表) + parametrize 取值 -> 多个 (方法, 段列表)。"""
    method, segs = match
    return [(method, one) for one in expand_segs(segs, pvals)]


def attr_urls(node, var_urls, module_funcs, binds):
    """断言左侧表达式 -> 承载该请求的 URL 段列表。"""
    if isinstance(node, ast.Name):
        return var_urls.get(node.id, [])
    if isinstance(node, ast.Call):
        segs = call_segments(node, module_funcs, module_funcs, binds, 0)
        return segs or []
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
        # v8：可达性。只有 test_ 函数本人、或被某个 test_ 函数**直接调用**的同文件 helper 才算数；
        # 死 helper（没有任何 test_ 调用）里的断言不再计入 covered。
        reachable_helpers = set()
        for candidate in module_funcs.values():
            if not candidate.name.startswith("test_"):
                continue
            for node in ast.walk(candidate):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    if node.func.id in module_funcs:
                        reachable_helpers.add(node.func.id)
        # v5：helper 内断言 .status_code、响应对象作为形参传入 -> 记录 (形参名, 状态码)
        helper_param_status = {}
        for helper_name, helper in module_funcs.items():
            pairs = []
            for node in ast.walk(helper):
                if not isinstance(node, ast.Compare):
                    continue
                left = node.left
                right = node.comparators[0] if node.comparators else None
                if isinstance(left, ast.Tuple) and isinstance(right, ast.Tuple):
                    pairs.extend(zip(left.elts, right.elts))
                else:
                    pairs.append((left, right))
            formals = {a.arg for a in helper.args.args}
            for left, right in pairs:
                if (
                    isinstance(left, ast.Attribute)
                    and left.attr == "status_code"
                    and isinstance(left.value, ast.Name)
                    and left.value.id in formals
                    and isinstance(right, ast.Constant)
                    and isinstance(right.value, int)
                ):
                    helper_param_status.setdefault(helper_name, set()).add(
                        (left.value.id, str(right.value))
                    )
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
                                expand_match(one, pvals)
                            )
                    else:
                        segs = expr_segments(node.value)
                        if segs and segs[0] == ("lit", "api"):
                            var_urls.setdefault(targets[0].id, []).append((None, segs))
            found = set()

            def mark(matches, status):
                for method, segs in matches:
                    if not isinstance(segs, (list, tuple)) or not segs:
                        continue
                    if not all(isinstance(x, tuple) and len(x) == 2 for x in segs):
                        continue
                    for (op_method, lock_segs), codes in ops.items():
                        if status not in codes:
                            continue
                        # v6：方法一起比；方法未知（非字面量 .request）时才退回按路径匹配
                        if method is not None and method != op_method:
                            continue
                        if seg_match(list(segs), lock_segs, LITERAL_PATHS):
                            found.add((op_method, lock_segs, status))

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
            # v5：helper 里的 status_code 断言，按调用点实参归属回本函数
            for node in ast.walk(fn):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                    continue
                asserted = helper_param_status.get(node.func.id)
                callee = module_funcs.get(node.func.id)
                if not asserted or callee is None or callee is fn:
                    continue
                formals = [a.arg for a in callee.args.args]
                for pname, status in asserted:
                    if pname not in formals:
                        continue
                    idx = formals.index(pname)
                    arg = node.args[idx] if idx < len(node.args) else None
                    if arg is None:
                        for kw in node.keywords:
                            if kw.arg == pname:
                                arg = kw.value
                    if isinstance(arg, ast.Name):
                        mark(var_urls.get(arg.id, []), status)
            if fn.name.startswith("test_"):
                test_funcs += 1
                node_id = f"{module}::{fn.name}"
                for key in found:
                    attrib[key].add(node_id)
            if fn.name.startswith("test_") or fn.name in reachable_helpers:
                cov |= found

# ---------- 可达性：Service/app 里的 throw/return 点（含跨包闭包） ----------
ROUTE_METHODS = {"get", "post", "put", "patch", "delete", "head"}
GUARD_401 = {"_actor", "_guard", "_require_session"}
GUARD_403 = {"check_csrf", "_require_permission", "_require_permissions", "_guard"}
GUARD_428 = {"_if_match_version"}
SCALAR_CONSTRAINED = {
    "UUID", "int", "float", "datetime", "date", "Decimal", "bool", "EmailStr",
}
NON_MODEL = {"Request", "Response", "BackgroundTasks", "str", "bytes", "dict", "list"}
CONSTRAINED_CALLS = {"Query", "Path", "Body", "Header", "Cookie", "Form", "Field"}
CONSTRAINT_KW = {
    "ge", "le", "gt", "lt", "min_length", "max_length", "pattern", "regex",
    "min_items", "max_items",
}
SHARED_RESPONSES = (
    "AUTH_ERROR_RESPONSES",
    "ERROR_RESPONSES",
    "PRECONDITION_RESPONSES",
    "ONBOARDING_RESPONSES",
)


def module_name(path):
    rel = os.path.relpath(path, "Service")
    return ".".join(rel[:-3].split(os.sep))


def ann_name(node):
    if node is None:
        return None
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript):
        return ann_name(node.value)
    if isinstance(node, ast.BinOp):
        return ann_name(node.left) or ann_name(node.right)
    return None


def status_literals(call_node):
    out = set()
    for kw in call_node.keywords:
        if kw.arg == "status_code" and isinstance(kw.value, ast.Constant):
            if isinstance(kw.value.value, int):
                out.add(str(kw.value.value))
    return out


def funcs_of(tree):
    return {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def import_aliases(tree, dotted):
    """别名 -> ("module"|"func", 目标点分名)。支持跨包 import。"""
    aliases = {}
    pkg = dotted.split(".")
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                base = ".".join(pkg[: len(pkg) - node.level])
                module = f"{base}.{node.module}" if node.module else base
            else:
                module = node.module or ""
            for name in node.names:
                alias = name.asname or name.name
                target = f"{module}.{name.name}"
                # `from pkg import service` 导入的是模块，不是函数：按模块索引判断
                aliases[alias] = (
                    "module" if node.module is None or target in modules else "func",
                    target,
                )
        elif isinstance(node, ast.Import):
            for name in node.names:
                alias = name.asname or name.name.split(".")[0]
                aliases[alias] = ("module", name.name)
    return aliases


_ALIAS_CACHE = {}
_UNIVERSE_CACHE = {}


def _aliases_for(dotted):
    """模块的 import 别名（按模块缓存；再导出 facade 的解析要用）。"""
    cached = _ALIAS_CACHE.get(dotted)
    if cached is None:
        info = by_dotted.get(dotted)
        cached = import_aliases(info[1], dotted) if info else {}
        _ALIAS_CACHE[dotted] = cached
    return cached


def _universe_for(dotted):
    """模块自身 + 同目录 sibling 的 def：name -> (函数节点, 所属模块点分名)。

    存「所属模块」是为了递归时能切到被调方自己的上下文；旧版只存函数节点、
    递归时沿用调用方 ctx，第二跳跨包与再导出 facade 因此解析不到。

    v11：本模块自己的 def **优先**，sibling 只补本模块没有的名字（`setdefault`）。
    旧版无条件用 sibling 覆盖，会把同名 helper 串到别的模块（如 four
    `_conflict_from_integrity` 全部落到 roles.py），归因行号因此记错。
    """
    cached = _UNIVERSE_CACHE.get(dotted)
    if cached is not None:
        return cached
    out = {name: (fn, dotted) for name, fn in modules.get(dotted, {}).items()}
    info = by_dotted.get(dotted)
    if info:
        pkg_dir = os.path.dirname(info[0])
        for pkg_name in sorted(os.listdir(pkg_dir)):
            if not pkg_name.endswith(".py"):
                continue
            sibling = dotted.rsplit(".", 1)[0] + "." + pkg_name[:-3]
            for name, fn in modules.get(sibling, {}).items():
                out.setdefault(name, (fn, sibling))
    _UNIVERSE_CACHE[dotted] = out
    return out


def _resolve(dotted, name, hops=0):
    """在 dotted 模块里按名字取函数；它只是再导出时跟随别名（最多 4 跳）。"""
    fn = modules.get(dotted, {}).get(name)
    if fn is not None:
        return fn, dotted
    if hops > 4:
        return None
    alias = _aliases_for(dotted).get(name)
    if alias is None or alias[0] != "func":
        return None
    mod, _, fname = alias[1].rpartition(".")
    return _resolve(mod, fname, hops + 1)


def _dep_name(node):
    """`Depends(x)` / `Security(x)` 里的 x 名；不是这两种调用返回 None。"""
    if not isinstance(node, ast.Call) or not node.args:
        return None
    callee = node.func
    cname = callee.id if isinstance(callee, ast.Name) else getattr(callee, "attr", None)
    if cname not in ("Depends", "Security"):
        return None
    arg = node.args[0]
    return arg.id if isinstance(arg, ast.Name) else getattr(arg, "attr", None)


def _annotated_metadata(annotation):
    """`Annotated[T, ...]` 的元数据表达式列表；不是 Annotated 返回空。"""
    if isinstance(annotation, ast.Subscript) and ann_name(annotation.value) == "Annotated":
        sl = annotation.slice
        return list(sl.elts) if isinstance(sl, ast.Tuple) else [sl]
    return []


def _signature_dep_names(fn):
    """形参上的依赖入口：default 形式与 `Annotated[...]` 元数据形式都收。"""
    pos = list(getattr(fn.args, "posonlyargs", [])) + list(fn.args.args)
    defaults = [None] * (len(pos) - len(fn.args.defaults)) + list(fn.args.defaults)
    pairs = list(zip(pos, defaults)) + list(zip(fn.args.kwonlyargs, fn.args.kw_defaults))
    names = []
    for arg, default in pairs:
        name = _dep_name(default)
        if name is not None:
            names.append(name)
        for meta in _annotated_metadata(arg.annotation):
            name = _dep_name(meta)
            if name is not None:
                names.append(name)
    return names


def _resolve_dep(dotted, name):
    """依赖名 -> (函数节点, 所属模块)。

    先查本模块/同目录，再按 import 别名跨包解析；security scheme 变量
    （如 `M_SESSION`）不是 `def`，解析不到即返回 None，不凭空造 401。
    """
    if not name:
        return None
    pair = _universe_for(dotted).get(name)
    if pair is not None:
        return pair
    alias = _aliases_for(dotted).get(name)
    if alias is not None and alias[0] == "func":
        mod, _, fname = alias[1].rpartition(".")
        return _resolve(mod, fname)
    return None


def reachable(fn, dotted, depth=0, seen=None, src=None, skip_fallback=False):
    """handler 及其可解析被调方里能产出的状态码。

    递归时切到**被调方自己所属的模块**上下文（`_universe_for` / `_aliases_for`），
    并按再导出 facade 解析符号，所以第二跳跨包 raise 与 facade 之后的 raise 都能解析到。
    依赖入口（decorator 与签名 `Depends/Security`）同样递归；签名依赖自身再递归。

    `src` 非空时顺带记录每个状态码的来源（`guard:<name>` 或 `文件:行`），供三栏
    归因与文档行号引用；`skip_fallback=True` 时不进兜底 helper（IntegrityError ->
    ServiceError 的包装），得到 hard 口径。
    """
    seen = set() if seen is None else seen
    if depth > 5 or fn in seen:
        return set()
    seen.add(fn)
    if skip_fallback and fn.name in FALLBACK_HELPERS.get(dotted, ()):
        return set()
    universe = _universe_for(dotted)
    aliases = _aliases_for(dotted)
    out = set()

    def note(status, site):
        out.add(status)
        if src is not None:
            src.setdefault(status, set()).add(site)

    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
        if name is None:
            continue
        if name in GUARD_401:
            note("401", "guard:" + name)
        if name in GUARD_403:
            note("403", "guard:" + name)
        if name in GUARD_428:
            out |= {"428", "400"}
            if src is not None:
                src.setdefault("428", set()).add("guard:" + name)
        for status in status_literals(node):
            note(status, f"{_file_of(dotted)}:{node.lineno}")
        pair = None
        if isinstance(func, ast.Name):
            pair = universe.get(name)
            if pair is None:
                alias = aliases.get(name)
                if alias is not None and alias[0] == "func":
                    mod, _, fname = alias[1].rpartition(".")
                    pair = _resolve(mod, fname)
        elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            alias = aliases.get(func.value.id)
            if alias is not None and alias[0] == "module":
                pair = _resolve(alias[1], name)
        if pair is not None:
            target, target_module = pair
            if target is not fn:
                out |= reachable(
                    target, target_module, depth + 1, seen, src=src, skip_fallback=skip_fallback
                )
    for name in _signature_dep_names(fn):
        pair = _resolve_dep(dotted, name)
        if pair is not None and pair[0] is not fn:
            out |= reachable(
                pair[0], pair[1], depth + 1, seen, src=src, skip_fallback=skip_fallback
            )
    return out


def validation_reachable(fn):
    """FastAPI 请求校验会返回 422：受约束参数（含 Annotated 元数据）或 Pydantic 请求体。"""
    pos = list(getattr(fn.args, "posonlyargs", [])) + list(fn.args.args)
    defaults = [None] * (len(pos) - len(fn.args.defaults)) + list(fn.args.defaults)
    pairs = list(zip(pos, defaults)) + list(zip(fn.args.kwonlyargs, fn.args.kw_defaults))
    for arg, default in pairs:
        name = ann_name(arg.annotation)
        if name in SCALAR_CONSTRAINED:
            return True
        if name and name[0].isupper() and name not in NON_MODEL:
            return True
        if isinstance(default, ast.Call) and isinstance(default.func, ast.Name):
            if default.func.id in CONSTRAINED_CALLS:
                if any(kw.arg in CONSTRAINT_KW for kw in default.keywords):
                    return True
        for meta in _annotated_metadata(arg.annotation):
            if not isinstance(meta, ast.Call):
                continue
            fname = meta.func.id if isinstance(meta.func, ast.Name) else getattr(meta.func, "attr", None)
            if fname in CONSTRAINED_CALLS and any(kw.arg in CONSTRAINT_KW for kw in meta.keywords):
                return True
    return False


def norm_route(path):
    return tuple(
        "{param}" if seg.startswith("{") else seg
        for seg in path.strip("/").split("/")
        if seg
    )


# 全仓模块索引：点分模块名 -> 函数
modules = {}
trees = {}
for root, _, files in os.walk("Service/app"):
    for fname in files:
        if not fname.endswith(".py"):
            continue
        path = os.path.join(root, fname)
        try:
            tree = ast.parse(open(path, encoding="utf-8").read())
        except SyntaxError:
            continue
        dotted = module_name(path)
        trees[path] = (dotted, tree)
        modules[dotted] = funcs_of(tree)

by_dotted = {dotted: (path, tree) for path, (dotted, tree) in trees.items()}


def _mount_prefixes():
    """(点分模块, router 变量名) -> `include_router` 的挂载前缀。

    从 `app/main.py` 推导，不再硬拼 `/api/v1`：`contracts_router` 是无前缀挂载的
    （`/health`、`/version`），硬拼会把这 2 个 op 永远匹配不上 lock。
    """
    info = by_dotted.get("app.main")
    if info is None:
        return {}
    imported = {}
    for node in ast.walk(info[1]):
        if isinstance(node, ast.ImportFrom) and node.module:
            for name in node.names:
                imported[name.asname or name.name] = (node.module, name.name)
    mounts = {}
    for node in ast.walk(info[1]):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        fname = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        if fname != "include_router" or not node.args:
            continue
        arg = node.args[0]
        target = arg.id if isinstance(arg, ast.Name) else None
        prefix = ""
        for kw in node.keywords:
            if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                prefix = kw.value.value.rstrip("/")
        if target in imported:
            mounts[imported[target]] = prefix
    return mounts


mount_prefix = _mount_prefixes()


def _file_of(dotted):
    """点分模块 -> 相对 Service 的文件路径（归因输出用）。"""
    info = by_dotted.get(dotted)
    return os.path.relpath(info[0], "Service") if info else dotted


def _is_fallback_helper(fn):
    """IntegrityError -> ServiceError 的兜底包装（如 `_conflict_from_integrity`）。

    判据看语义而不是名字：返回注解是 `ServiceError`，且至少一个形参注解是
    `IntegrityError`。只有这种函数抛出的状态码算「兜底可达」，进 excluded/qualified
    分栏；普通业务分支不看。
    """
    if ann_name(fn.returns) != "ServiceError":
        return False
    pos = (
        list(getattr(fn.args, "posonlyargs", []))
        + list(fn.args.args)
        + list(fn.args.kwonlyargs)
    )
    return any(ann_name(arg.annotation) == "IntegrityError" for arg in pos)


FALLBACK_HELPERS = {
    dotted: {name for name, fn in funcs.items() if _is_fallback_helper(fn)}
    for dotted, funcs in modules.items()
}

QUALIFIED_PATH = "docs/quality/negative-coverage-qualified.json"
QUALIFIED_FIELDS = (
    "method",
    "path",
    "status",
    "reason",
    "evidence",
    "review_date",
    "reviewer",
    "ledger_ref",
    "recheck_days",
)


def _evidence_problem(evidence):
    """evidence 每条形如 `文件:行`：文件必须存在，行号必须落在文件行数内。"""
    for item in evidence:
        text = str(item)
        match = re.match(r"^(.+):(\d+)$", text)
        if not match:
            return f"evidence 形状不对（应为 文件:行）: {text}"
        path, lineno = match.group(1), int(match.group(2))
        if not os.path.isfile(path):
            return f"evidence 文件不存在: {path}"
        try:
            with open(path, encoding="utf-8") as handle:
                total = sum(1 for _ in handle)
        except OSError as exc:
            return f"evidence 文件不可读: {path} ({exc})"
        if lineno < 1 or lineno > total:
            return f"evidence 行号越界: {text}（文件 {total} 行）"
    return None


def load_qualified():
    """读人工 qualified 清单；返回 ([(key, status, entry)], [problems])。

    fail-closed：文件缺失/不可解析/字段不全/重复/method·path 形状不对/已过期/
    evidence 行号越界，都算问题，由调用方非零退出。空 `entries: []` 是合法状态。
    不在代码里写声明表：清单只存 op/status、理由、行号证据、复查日期与台账编号。
    """
    try:
        with open(QUALIFIED_PATH, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return [], [f"{QUALIFIED_PATH} 不存在"]
    except (OSError, ValueError) as exc:
        return [], [f"{QUALIFIED_PATH} 不可解析: {exc}"]
    if not isinstance(data, dict):
        return [], [f"{QUALIFIED_PATH} 顶层必须是对象（version + entries）"]
    raw_entries = data.get("entries")
    if not isinstance(raw_entries, list):
        return [], [f"{QUALIFIED_PATH} 的 entries 必须是数组（空数组合法）"]
    entries, seen, problems = [], set(), []
    today = datetime.date.today()
    for idx, item in enumerate(raw_entries):
        where = f"entries 第 {idx + 1} 条"
        if not isinstance(item, dict):
            problems.append(f"{where}不是对象")
            continue
        missing = [f for f in QUALIFIED_FIELDS if item.get(f) in (None, "", [])]
        if missing:
            problems.append(f"{where}缺字段 {missing}")
            continue
        status = str(item["status"])
        if status not in TARGET:
            problems.append(f"{where} status 不在 {TARGET}: {status}")
            continue
        method = str(item["method"]).lower()
        path = str(item["path"])
        if method not in ROUTE_METHODS or not path.startswith("/"):
            problems.append(f"{where} method/path 不对: {item['method']} {item['path']}")
            continue
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(item["review_date"])):
            problems.append(f"{where} review_date 非 YYYY-MM-DD: {item['review_date']}")
            continue
        try:
            reviewed = datetime.date.fromisoformat(str(item["review_date"]))
            recheck_days = int(item["recheck_days"])
        except (TypeError, ValueError):
            problems.append(f"{where} review_date/recheck_days 不可解析")
            continue
        if reviewed + datetime.timedelta(days=recheck_days) < today:
            problems.append(
                f"{where} 已过期（review_date={reviewed} + {recheck_days} 天 < {today}，"
                f"ledger_ref={item['ledger_ref']}），需复查"
            )
            continue
        problem = _evidence_problem(item["evidence"])
        if problem:
            problems.append(f"{where} {problem}")
            continue
        key = (method, norm_route(path))
        if (key, status) in seen:
            problems.append(f"{where}重复: {method.upper()} {path} {status}")
            continue
        seen.add((key, status))
        entries.append((key, status, item))
    return entries, problems

reach = {}
reach_hard = {}
meta = {}
sources = {}
noise_only = {}
for path, (dotted, tree) in trees.items():
    router_prefix = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or not isinstance(node.value, ast.Call):
            continue
        callee = node.value.func
        cname = callee.id if isinstance(callee, ast.Name) else getattr(callee, "attr", None)
        if cname != "APIRouter":
            continue
        prefix = ""
        for kw in node.value.keywords:
            if kw.arg == "prefix" and isinstance(kw.value, ast.Constant):
                if isinstance(kw.value.value, str):
                    prefix = kw.value.value.rstrip("/")
        router_prefix[target.id] = prefix
    for fn in tree.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deco in getattr(fn, "decorator_list", []):
            if not (isinstance(deco, ast.Call) and isinstance(deco.func, ast.Attribute)):
                continue
            method = deco.func.attr
            if method not in ROUTE_METHODS or not deco.args:
                continue
            route_arg = deco.args[0]
            if not isinstance(route_arg, ast.Constant) or not isinstance(route_arg.value, str):
                continue
            route = route_arg.value
            owner = deco.func.value.id if isinstance(deco.func.value, ast.Name) else "router"
            prefix = router_prefix.get(owner, "")
            mount = mount_prefix.get((dotted, owner), "")
            full_route = route if route.startswith("/api/v1") else mount + prefix + route
            key = (method, norm_route(full_route))
            deps = []
            for kw in deco.keywords:
                if kw.arg != "dependencies" or not isinstance(kw.value, (ast.List, ast.Tuple)):
                    continue
                for el in kw.value.elts:
                    dep_name = _dep_name(el)
                    if dep_name is None:
                        continue
                    dep_pair = _resolve_dep(dotted, dep_name)
                    if dep_pair is not None and dep_pair[0] is not fn:
                        deps.append(dep_pair)
            has_422 = validation_reachable(fn)
            meta[key] = (fn, dotted, deps, has_422)
            found_src = {}
            found = reachable(fn, dotted, src=found_src)
            for dep_fn, dep_mod in deps:
                found |= reachable(dep_fn, dep_mod, 0, set(), src=found_src)
            if has_422:
                found.add("422")
            reach.setdefault(key, set()).update(found)
            for status, sites in found_src.items():
                sources.setdefault(key, {}).setdefault(status, set()).update(sites)
            for kw in deco.keywords:
                if kw.arg != "responses":
                    continue
                text = ast.unparse(kw.value)
                explicit = set()
                if isinstance(kw.value, ast.Dict):
                    for k in kw.value.keys:
                        if isinstance(k, ast.Constant) and isinstance(k.value, int):
                            explicit.add(str(k.value))
                if any(name in text for name in SHARED_RESPONSES):
                    for status in TARGET:
                        if status not in explicit:
                            noise_only.setdefault(key, set()).add(status)

# --- v11：三栏口径（有效分母 = hard + qualified；excluded 不入门禁）---
for key, (fn, dotted, deps, has_422) in meta.items():
    hard = reachable(fn, dotted, skip_fallback=True)
    for dep_fn, dep_mod in deps:
        hard |= reachable(dep_fn, dep_mod, 0, set(), skip_fallback=True)
    if has_422:
        hard.add("422")
    reach_hard.setdefault(key, set()).update(hard)

qualified_entries, problems = load_qualified()
for key, status, item in qualified_entries:
    label = f"{item['method'].upper()} {item['path']}"
    if key not in ops:
        problems.append(f"qualified 条目不在 lock: {label} {status}")
    elif status not in reach.get(key, set()):
        problems.append(f"qualified 条目已不在可达集: {label} {status}")
    elif status not in reach_hard.get(key, set()):
        problems.append(f"qualified 与 excluded 冲突（只来自兜底 helper）: {label} {status}")
if problems:
    for problem in problems:
        print("QUALIFIED-INVALID:", problem)
    sys.exit(2)

qualified = {}
for key, status, _item in qualified_entries:
    qualified.setdefault(status, set()).add(key)

declared_by_status = {s: [k for k in ops if s in ops[k]] for s in TARGET}
hard = {}
excluded = {}
effective = {}
for status in TARGET:
    reached = {k for k in declared_by_status[status] if status in reach.get(k, set())}
    quals = qualified.get(status, set())
    hard_set = {k for k in reached if status in reach_hard.get(k, set())} - quals
    hard[status] = hard_set
    excluded[status] = reached - hard_set - quals
    effective[status] = hard_set | quals

effective_statuses = {}
for status in TARGET:
    for key in effective[status]:
        effective_statuses.setdefault(key, set()).add(status)

print(f"main_ops={len(ops)} scanned_funcs={scanned_funcs} test_funcs={test_funcs}")
print(f"routes_scanned={len(reach)} api_files={len(trees)}")
print("status reachable covered gap")
rows = {}
for status in TARGET:
    declared_ops = [k for k in ops if status in ops[k]]
    reachable_ops = [k for k in declared_ops if k in effective[status]]
    covered_ops = [k for k in declared_ops if (k[0], k[1], status) in cov]
    covered_reachable = [k for k in covered_ops if k in reachable_ops]
    gap = [k for k in reachable_ops if k not in covered_ops]
    rows[status] = {
        "reachable": len(reachable_ops),
        "covered": len(covered_reachable),
        "gap": len(gap),
        "hard": len(hard[status]),
        "qualified": len(qualified.get(status, set())),
        "excluded": len(excluded[status]),
        "gap_ops": gap,
        "missing": [f"{m.upper()} /{ '/'.join(s)}" for (m, s) in gap],
        "covered_but_not_reachable": [f"{m.upper()} /{ '/'.join(s)}" for (m, s) in covered_ops if (m, s) not in reachable_ops],
        "covered_by": {
            f"{m.upper()} /{ '/'.join(s)}": sorted(attrib.get((m, s, status), set()))
            for (m, s) in covered_ops
        },
        "sources": {
            f"{m.upper()} /{ '/'.join(s)}": {
                st: sorted(sites) for st, sites in sorted(sources.get((m, s), {}).items())
            }
            for (m, s) in declared_ops
            if (m, s) in sources
        },
    }
    print(
        f"  {status} {len(reachable_ops):4d} {len(covered_reachable):4d} {len(gap):4d}"
    )

print("\n三栏（有效分母 = hard + qualified；excluded 不入门禁）：")
print("status hard qualified excluded")
for status in TARGET:
    print(
        f"  {status} {len(hard[status]):4d} {len(qualified.get(status, set())):4d} "
        f"{len(excluded[status]):4d}"
    )
print("口径①：qualified ⊆ hard（hard 可达、审阅人判定产品面构造不出）")
print("口径②：excluded 只表示「可达全部来自兜底 helper」（IntegrityError -> ServiceError），不入分母")
print("口径③：qualified 与 excluded 互斥——把 excluded 的格子写进清单会 fail-closed（exit 2）")

if qualified_entries:
    print("\nqualified 明细（来源 docs/quality/negative-coverage-qualified.json）：")
    for key, status, item in qualified_entries:
        print(
            f"  {key[0].upper()} /{'/'.join(key[1])} {status} "
            f"evidence={'/'.join(item['evidence'])} review_date={item['review_date']} "
            f"reviewer={item['reviewer']} ledger_ref={item['ledger_ref']}"
        )
else:
    print(
        "\nqualified=0（entries: [] 合法状态；fail-closed 检查已执行、未静默跳过）"
    )

if any(excluded.values()):
    print("\nexcluded 明细（只来自兜底 helper，不入门禁）：")
    for status in TARGET:
        for key in sorted(excluded[status]):
            print(
                f"  {key[0].upper()} /{'/'.join(key[1])} {status} "
                f"sources={sorted(sources.get(key, {}).get(status, ()))}"
            )

print("\n缺口（reachable − covered）前 10：")
for status in ("401", "403", "404", "409", "422"):
    ops_gap = rows[status]["gap_ops"]
    print(f"  [{status}] gap={len(ops_gap)}")
    for method, segs in ops_gap[:10]:
        print("    MISSING", status, method.upper(), "/" + "/".join(segs))

print("\n共享响应继承噪音（声明来自共享 dict 展开、且代码里不可达）：")
noise_total = 0
for status in ("401", "403", "404", "409", "422"):
    items = []
    for key, statuses in noise_only.items():
        if status in statuses and key in ops and status in ops[key]:
            if status not in effective_statuses.get(key, set()):
                items.append(key)
    noise_total += len(items)
    print(f"  [{status}] noise={len(items)}", end="")
    if items:
        print("  例:", ", ".join(f"{m.upper()} /{'/'.join(s)}" for m, s in items[:3]))
    else:
        print()
print(f"  噪音合计={noise_total}（声明口径里并不代表该 handler 能返回的状态）")

print("\n覆盖了但不可达（说明可达判据偏保守，需人工看）：")
for status in ("401", "403", "404", "409", "422"):
    lst = rows[status]["covered_but_not_reachable"]
    if lst:
        print(f"  [{status}] {len(lst)} 例:", "; ".join(lst[:5]))

if "--json" in sys.argv:
    print(
        json.dumps(
            {s: {k: v for k, v in rows[s].items() if k != "gap_ops"} for s in rows},
            ensure_ascii=False,
            indent=1,
        )
    )
