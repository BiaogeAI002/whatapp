"""手写 OpenAPI 与锁工件的 422 声明必须逐 op 对齐。

锁由运行时导出，手写件人工维护，两边会漂移。这里做双向断言：

1. 两边操作集合相等（归一化 `/api/v1` 前缀与路径参数名后）；
2. 手写的 422 集合 == 锁的 422 集合 − 显式白名单；
3. 白名单里的每一条都必须自证「产生不了 422」（无参数、无请求体），
   防止后来者把新漏项塞进白名单了事；
4. 除白名单外，锁有而手写没有的 422 一律失败，手写多出来的也一律失败。

只读契约工件，不起来服务、不连数据库。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parents[3]
LOCK_PATH = SERVICE_ROOT / "contracts" / "openapi.lock.json"
HANDWRITTEN_PATH = SERVICE_ROOT.parent / "docs" / "api" / "OPENAPI-31.json"

_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}
_PATH_PARAM = re.compile(r"\{[^}]*\}")

# 锁声明了 422、手写件故意不声明的操作。
# 这两条既无 path/query/header 参数，也无 requestBody，FastAPI/Pydantic 没有
# 任何输入可校验，运行时产生不了 422；手写件省略是对的，不是漏声明。
# 新增成员必须在这里写明理由，并由下方断言证明它真的无参数、无请求体。
_422_NOT_POSSIBLE: dict[tuple[str, str], str] = {
    ("GET", "/dashboard"): "无参数、无请求体，产生不了 422",
    ("GET", "/products"): "无参数、无请求体，产生不了 422",
}


def _normalize(path: str) -> str:
    """/api/v1/foo/{bar_id} -> /foo/{}；/health 保持原样。"""
    stripped = path[len("/api/v1") :] if path.startswith("/api/v1") else path
    return _PATH_PARAM.sub("{}", stripped)


def _operations(document: dict) -> dict[tuple[str, str], dict]:
    operations: dict[tuple[str, str], dict] = {}
    for path, item in document["paths"].items():
        for method, operation in item.items():
            if method in _METHODS:
                key = (method.upper(), _normalize(path))
                assert key not in operations, f"重复操作 {key}"
                operations[key] = operation
    return operations


def _has_422(operation: dict) -> bool:
    return "422" in (operation.get("responses") or {})


def _documents() -> tuple[dict, dict]:
    return (
        json.loads(LOCK_PATH.read_text(encoding="utf-8")),
        json.loads(HANDWRITTEN_PATH.read_text(encoding="utf-8")),
    )


def test_operation_sets_are_equal() -> None:
    lock, handwritten = _documents()
    lock_ops = _operations(lock)
    hand_ops = _operations(handwritten)
    assert len(lock_ops) == 205
    assert set(lock_ops) == set(hand_ops), {
        "only_lock": sorted(set(lock_ops) - set(hand_ops)),
        "only_hand": sorted(set(hand_ops) - set(lock_ops)),
    }


def test_handwritten_422_matches_lock_minus_whitelist() -> None:
    lock, handwritten = _documents()
    lock_ops = _operations(lock)
    hand_ops = _operations(handwritten)

    lock_422 = {key for key, op in lock_ops.items() if _has_422(op)}
    hand_422 = {key for key, op in hand_ops.items() if _has_422(op)}
    expected = lock_422 - set(_422_NOT_POSSIBLE)

    assert len(lock_422) == 205, "锁侧 422 应覆盖全部 operation"
    assert hand_422 == expected, {
        "missing_in_handwritten": sorted(expected - hand_422),
        "extra_in_handwritten": sorted(hand_422 - expected),
    }


def test_whitelist_entries_really_cannot_raise_422() -> None:
    """白名单不是免死金牌：每条都必须证明没有可校验的输入。"""
    lock, _ = _documents()
    lock_ops = _operations(lock)
    for key, reason in _422_NOT_POSSIBLE.items():
        assert reason, f"{key} 必须写明理由"
        assert key in lock_ops, f"{key} 不在锁里，白名单项必须是真实差异"
        operation = lock_ops[key]
        assert not (operation.get("parameters") or []), f"{key} 有参数，白名单不成立"
        assert "requestBody" not in operation, f"{key} 有请求体，白名单不成立"


def test_whitelist_entries_are_the_only_omissions() -> None:
    """白名单里的每一条都必须是「锁有、手写没有」，否则应删掉这条白名单。"""
    lock, handwritten = _documents()
    lock_ops = _operations(lock)
    hand_ops = _operations(handwritten)
    for key in _422_NOT_POSSIBLE:
        assert _has_422(lock_ops[key]), f"{key} 锁里没有 422，白名单项无意义"
        assert not _has_422(hand_ops[key]), f"{key} 手写已声明 422，白名单项应删除"
