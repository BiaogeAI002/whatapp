"""422 负向覆盖：identity 字典三格 —— query `limit` 越界（VALIDATION_FAILED）。

    GET /roles        ?limit=101   identity/api.py:975-984   Query(ge=1, le=100)
    GET /permissions  ?limit=101   identity/api.py:1095-1103 Query(ge=1, le=100)
    GET /menus        ?limit=101   identity/api.py:1117-1125 Query(ge=1, le=100)

三格的 422 都发生在进入 handler 之前（请求参数校验），与 handler 体内的门无关：

  1. `dependencies=[Depends(M_SESSION)]` 只是 `APIKeyCookie(auto_error=False)`，本身不抛
     401；真正 401 来自 handler 首句 `_actor(request)`。校验阶段排在 handler 之前，
     所以带不带会话都到不了 401——本用例仍带**合法会话**，避免把 422 写成“靠 401 拦住”。
  2. `roles.read` 权限门只在 GET /roles 的 handler 体内；/permissions 与 /menus 没有
     权限码门。三格的 actor 是持 `roles.read` + `roles.update` 的管理员（登录走 MFA
     202 → verify），所以权限门这道也走不到。
  3. 三个 GET 都只读，不校验 CSRF；带 Origin 仅为与本目录其它用例保持一致。

正向对照：同 op、同路径，把 `limit` 换成合法值 1 → 200，证明 422 来自参数而不是路径/会话。
"""

from tests.integration.identity.test_404_roles import (  # noqa: F401
    _ORIGIN,
    _seed_role_admin,
)

_LIMIT_FIELD = "limit"


def _assert_validation(response) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED", error
    fields = [detail["field"] for detail in error["details"]]
    assert any(
        name == _LIMIT_FIELD or name.endswith(f".{_LIMIT_FIELD}") for name in fields
    ), fields


def test_roles_list_rejects_out_of_range_limit(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _seed_role_admin(client, db_engine, make_tenant, make_user, mfa_keyring)

    denied = client.get("/api/v1/roles", params={"limit": 101}, headers=_ORIGIN)
    _assert_validation(denied)

    allowed = client.get("/api/v1/roles", params={"limit": 1}, headers=_ORIGIN)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["page"]["limit"] == 1


def test_permissions_list_rejects_out_of_range_limit(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _seed_role_admin(client, db_engine, make_tenant, make_user, mfa_keyring)

    denied = client.get("/api/v1/permissions", params={"limit": 101}, headers=_ORIGIN)
    _assert_validation(denied)

    allowed = client.get("/api/v1/permissions", params={"limit": 1}, headers=_ORIGIN)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["page"]["limit"] == 1


def test_menus_list_rejects_out_of_range_limit(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _seed_role_admin(client, db_engine, make_tenant, make_user, mfa_keyring)

    denied = client.get("/api/v1/menus", params={"limit": 101}, headers=_ORIGIN)
    _assert_validation(denied)

    allowed = client.get("/api/v1/menus", params={"limit": 1}, headers=_ORIGIN)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["page"]["limit"] == 1
