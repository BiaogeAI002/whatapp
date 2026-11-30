"""B 声明层：Idempotency-Key 机读 pattern 与 428 可达性筛查。

只校验声明与运行时守卫一致，不改运行时校验/错误码：
- 锁与手写 OpenAPI 的每个 Idempotency-Key 参数都必须带严格的 16-128 ASCII pattern；
- pattern 与运行时 `_require_idempotency_key` 的边界一致（末尾换行按严格整串锚定处理）；
- 运行时可达 428 的 operation 必须在锁与手写 OpenAPI 声明 428 + If-Match；
- 反向：运行时不可达的 operation 不得声明 428（G10：428 不再随共享 ERROR_RESPONSES 下发）；
- 运行时要求 Idempotency-Key 的 operation 必须声明该头。
"""

import ast
import inspect
import json
import re
from pathlib import Path

from fastapi.routing import APIRoute

from app.contracts.schemas import IDEMPOTENCY_KEY_PATTERN
from app.main import create_app
from app.modules.identity.api import _require_idempotency_key
from app.modules.identity.services.common import ServiceError

SERVICE_ROOT = Path(__file__).resolve().parents[3]
LOCK_PATH = SERVICE_ROOT / "contracts" / "openapi.lock.json"
HANDWRITTEN_PATH = SERVICE_ROOT.parent / "docs" / "api" / "OPENAPI-31.json"

# 与 schemas.IDEMPOTENCY_KEY_PATTERN 同字面；单独写出便于在测试里显式编译。
EXPECTED_PATTERN = r"^[\u0000-\u007F]{16,128}(?![\s\S])"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _normalized(path: str) -> str:
    if path.startswith("/api/v1"):
        path = path[len("/api/v1"):]
    return re.sub(r"\{[^}]+\}", "{}", path)


def _operations(document: dict) -> dict[tuple[str, str], dict]:
    operations = {}
    for path, methods in document["paths"].items():
        for method, operation in methods.items():
            if isinstance(operation, dict):
                operations[(_normalized(path), method)] = operation
    return operations


def _walk_routes(routes):
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "original_router"):
            # 本地环境对 include_router 做了惰性包装；标准 FastAPI 直接是 APIRoute。
            yield from _walk_routes(route.original_router.routes)


_module_graphs: dict[str, dict[str, set[str]]] = {}


def _module_graph(path: str) -> dict[str, set[str]]:
    if path not in _module_graphs:
        tree = ast.parse(Path(path).read_text())
        graph: dict[str, set[str]] = {}
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                calls = {
                    call.func.id
                    for call in ast.walk(node)
                    if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                }
                calls |= {
                    call.func.attr
                    for call in ast.walk(node)
                    if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                }
                graph[node.name] = calls
        _module_graphs[path] = graph
    return _module_graphs[path]


def _reaches(endpoint, target: str) -> bool:
    path = inspect.getsourcefile(endpoint)
    if path is None:
        return False
    graph = _module_graph(path)
    seen: set[str] = set()
    stack = [endpoint.__name__]
    while stack:
        name = stack.pop()
        if name in seen:
            continue
        seen.add(name)
        calls = graph.get(name, set())
        if target in calls:
            return True
        stack.extend(call for call in calls if call in graph)
    return False


def _runtime_routes() -> list[tuple[tuple[str, str], object]]:
    app = create_app()
    pairs: list[tuple[tuple[str, str], object]] = []
    for route in _walk_routes(app.routes):
        for method in route.methods:
            pairs.append(((_normalized(route.path), method.lower()), route.endpoint))
    return pairs


def _idempotency_params(document: dict) -> dict[tuple[str, str], dict]:
    found = {}
    for key, operation in _operations(document).items():
        for parameter in operation.get("parameters") or []:
            if parameter.get("name") == "Idempotency-Key":
                found[key] = parameter
    return found


def _has_428(operation: dict) -> bool:
    return "428" in {str(code) for code in (operation.get("responses") or {})}


def _has_if_match(operation: dict) -> bool:
    return any(
        parameter.get("name") == "If-Match"
        for parameter in (operation.get("parameters") or [])
    )


def test_idempotency_pattern_is_declared_consistently():
    assert IDEMPOTENCY_KEY_PATTERN == EXPECTED_PATTERN
    lock = _idempotency_params(_load(LOCK_PATH))
    handwritten = _idempotency_params(_load(HANDWRITTEN_PATH))
    assert len(lock) == len(handwritten) == 27
    assert set(lock) == set(handwritten)
    for document_name, params in (("lock", lock), ("handwritten", handwritten)):
        for key, parameter in params.items():
            schema = parameter.get("schema") or {}
            assert parameter.get("required") is True, (document_name, key)
            assert schema.get("minLength") == 16, (document_name, key)
            assert schema.get("maxLength") == 128, (document_name, key)
            assert schema.get("pattern") == IDEMPOTENCY_KEY_PATTERN, (
                document_name,
                key,
            )


class _FakeRequest:
    def __init__(self, value: str | None) -> None:
        self._value = value
        self.headers = self

    def get(self, name: str) -> str | None:
        assert name == "Idempotency-Key"
        return self._value


def _guard_accepts(value: str | None) -> bool:
    try:
        _require_idempotency_key(_FakeRequest(value))  # type: ignore[arg-type]
    except ServiceError:
        return False
    return True


def test_idempotency_pattern_matches_runtime_guard_boundaries():
    compiled = re.compile(EXPECTED_PATTERN)
    include_newline = "A" * 16 + "\n"  # 17 位 ASCII，运行时接受
    over_limit = "A" * 128 + "\n"  # 129 位，运行时拒绝
    for value in (
        "A" * 15,
        "A" * 16,
        "A" * 128,
        "A" * 129,
        "客" * 16,
        include_newline,
        over_limit,
    ):
        assert (compiled.match(value) is not None) == _guard_accepts(
            value
        ), repr(value)
    # 129 位且末位是换行时：Python re / PCRE 的 `$` 会在末尾换行前命中而误接受
    # （原生 Node ECMAScript 的 `$` 不会，但仓外校验器引擎不确定）。pattern 用
    # (?![\s\S]) 严格锚定整串末尾，保证跨引擎一致，必须拒绝。
    dollar_anchored = re.compile(r"^[\u0000-\u007F]{16,128}$")
    assert dollar_anchored.match(over_limit) is not None
    assert compiled.match(over_limit) is None


def test_runtime_reachable_428_operations_are_declared():
    lock_ops = _operations(_load(LOCK_PATH))
    handwritten_ops = _operations(_load(HANDWRITTEN_PATH))
    reachable = []
    for key, endpoint in _runtime_routes():
        if not _reaches(endpoint, "_if_match_version"):
            continue
        reachable.append(key)
        assert key in lock_ops, f"运行时可达 428 但锁缺 operation: {key}"
        assert key in handwritten_ops, f"运行时可达 428 但手写 OpenAPI 缺 operation: {key}"
        for name, operations in (("lock", lock_ops), ("handwritten", handwritten_ops)):
            operation = operations[key]
            assert _has_428(operation), f"{name} 缺 428 声明: {key}"
            assert _has_if_match(operation), f"{name} 缺 If-Match 声明: {key}"
    assert len(reachable) == 43


def test_runtime_idempotency_operations_declare_header():
    lock_ops = _operations(_load(LOCK_PATH))
    handwritten_ops = _operations(_load(HANDWRITTEN_PATH))
    lock_params = _idempotency_params(_load(LOCK_PATH))
    handwritten_params = _idempotency_params(_load(HANDWRITTEN_PATH))
    guarded = []
    for key, endpoint in _runtime_routes():
        if not _reaches(endpoint, "_require_idempotency_key"):
            continue
        guarded.append(key)
        assert key in lock_params, f"运行时要求 Idempotency-Key 但锁缺声明: {key}"
        assert key in handwritten_params, f"手写 OpenAPI 缺 Idempotency-Key 声明: {key}"
        assert key in lock_ops and key in handwritten_ops
    assert len(guarded) == 27


def test_unreachable_operations_do_not_declare_428():
    # G10：共享 ERROR_RESPONSES 不再带 428；只有可达 operation 显式声明。
    # 集合相等而不是数条数：锁、手写都必须恰好等于运行时可达集合。
    lock_ops = _operations(_load(LOCK_PATH))
    handwritten_ops = _operations(_load(HANDWRITTEN_PATH))
    reachable = {
        key
        for key, endpoint in _runtime_routes()
        if _reaches(endpoint, "_if_match_version")
    }
    for name, operations in (("lock", lock_ops), ("handwritten", handwritten_ops)):
        declared = {key for key, operation in operations.items() if _has_428(operation)}
        extra = sorted(declared - reachable)
        missing = sorted(reachable - declared)
        assert not missing, f"{name} 缺 428 声明: {missing}"
        assert not extra, f"{name} 多报 428（运行时不可达）: {extra}"
        assert declared == reachable, (name, len(declared), len(reachable))
