"""422 负向覆盖：provider-configs 三格（VALIDATION_FAILED）。

    GET    /provider-configs        ?limit=101        connections/api.py:64-67（Query le=100）
    POST   /provider-configs        body name=""      connections/schemas.py:42（min_length=1）
    DELETE /provider-configs/{id}   id=not-a-uuid     connections/api.py:105（路径 UUID）

三格的 422 都发生在进入 handler 之前（FastAPI 请求校验）：

  · `dependencies=[Depends(M_SESSION)]` 是 `APIKeyCookie(auto_error=False)`，本身不抛 401；
    401 来自 `_guard` 里的 `_actor`，排在请求校验之后。
  · 权限门在 `_guard`（connections/api.py:38-44），顺序 `_actor` → `_require_permission`
    → `check_csrf`：GET 用 `connections.read`、POST 用 `connections.create`、
    DELETE 用 `connections.update`。三码都不在 ADMIN_PERMISSIONS，登录 200 直发会话。
  · POST/DELETE 的 CSRF 门在权限门之后，而请求校验又在 `_guard` 之前——非法形状先落 422。

夹具 `seed_operator` 来自 `tests/integration/connections/conftest.py`（本目录 conftest 转出），
一个只持三码的操作者会话；正向对照因此能真正穿门：GET limit=1 → 200、POST 合法 body → 201、
DELETE 合法 UUID（不存在）→ 404。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}
PERMS = ("connections.read", "connections.create", "connections.update")
_BAD_UUID = "not-a-uuid"


def _headers(csrf: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": csrf}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED", error
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def test_provider_configs_list_rejects_out_of_range_limit(client, seed_operator):
    _tenant, csrf = seed_operator(codes=PERMS)

    denied = client.get(
        "/api/v1/provider-configs", params={"limit": 101}, headers=_headers(csrf)
    )
    _assert_validation(denied, "limit")

    allowed = client.get(
        "/api/v1/provider-configs", params={"limit": 1}, headers=_headers(csrf)
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["page"]["limit"] == 1


def test_provider_config_create_rejects_empty_name(client, seed_operator):
    _tenant, csrf = seed_operator(codes=PERMS)

    denied = client.post(
        "/api/v1/provider-configs",
        json={"name": "", "provider": "evolution"},
        headers=_headers(csrf),
    )
    _assert_validation(denied, "name")

    allowed = client.post(
        "/api/v1/provider-configs",
        json={"name": f"cfg-{uuid.uuid4().hex[:8]}", "provider": "evolution"},
        headers=_headers(csrf),
    )
    assert allowed.status_code == 201, allowed.text


def test_provider_config_delete_rejects_non_uuid_id(client, seed_operator):
    _tenant, csrf = seed_operator(codes=PERMS)

    denied = client.delete(
        f"/api/v1/provider-configs/{_BAD_UUID}", headers=_headers(csrf)
    )
    _assert_validation(denied, "id")

    allowed = client.delete(
        f"/api/v1/provider-configs/{uuid.uuid4()}", headers=_headers(csrf)
    )
    assert allowed.status_code == 404, allowed.text
    assert allowed.json()["error"]["code"] == "RESOURCE_NOT_FOUND", allowed.text
