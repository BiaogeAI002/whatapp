"""422 负向覆盖：M 面三种「形状」三格（VALIDATION_FAILED）。

    GET /roles/{role_id}   role_id 非 UUID   identity/api.py:1025（路径参数）
    GET /online-members    ?limit=201        identity/api.py:636-640（Query le=200）
    GET /domains           ?limit=101        platform_tenants_api.py:343-345（le=100）

三处锚点都必须**带函数上下文**：`le=100` 在 platform_tenants_api.py 全文件命中 4 处
（74/177/282/345），裸串替换会改错行；RED 用的三个块各自命中 1。

三格的 422 都发生在进入 handler 之前（FastAPI 请求校验）：

  · `dependencies=[Depends(M_SESSION)]` 是 `APIKeyCookie(auto_error=False)`，不自己抛 401；
    401 来自 handler 内的 `_actor` / `m_actor`，排在请求校验之后。
  · 权限门（`roles.read` identity/api.py:1028、`members.read` :644、`domains.read`
    platform_tenants_api.py:353）也都在 handler 体内。
  · 三个 GET 只读，不校验 CSRF。

负向 actor 是同租户成员，持 `roles.read` + `members.read` + `domains.read` 三码
（均不在 `ADMIN_PERMISSIONS`，登录直接 200，不走 MFA）。这样正向对照能真正穿过权限门：
`/roles/{uuid}` 落 404（取行）、两个列表落 200——证明合法形状过了校验、422 不是被 403 顶出来的。
"""

import uuid

from app.modules.identity import security as sec
from tests.integration.identity.test_404_roles import _seed_role

_ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "lists422-password-123"
_BAD_UUID = "not-a-uuid"
_CODES = ("roles.read", "members.read", "domains.read")


def _login_actor(client, db_engine, make_tenant, make_user, make_membership) -> dict:
    tenant = make_tenant()
    user = make_user(password_hash=sec.hash_password(_PASSWORD))
    login_name = f"lists422-{uuid.uuid4().hex[:8]}"
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name=login_name,
        display_name=login_name,
        status="active",
    )
    _seed_role(
        db_engine,
        tenant["id"],
        name=f"role-{login_name}",
        codes=_CODES,
        member_id=member["id"],
    )
    client.cookies.clear()
    granted = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": login_name,
            "password": _PASSWORD,
        },
        headers=_ORIGIN,
    )
    assert granted.status_code == 200, granted.text
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    return {**member, "tenant": tenant, "login_name": login_name, "csrf": csrf}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED", error
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def test_role_detail_rejects_non_uuid_role_id(
    client, db_engine, make_tenant, make_user, make_membership
):
    _login_actor(client, db_engine, make_tenant, make_user, make_membership)

    denied = client.get(f"/api/v1/roles/{_BAD_UUID}", headers=_ORIGIN)
    _assert_validation(denied, "role_id")

    # 合法 UUID（不存在）→ 穿过校验、穿过 roles.read 门，落取行 404。
    allowed = client.get(f"/api/v1/roles/{uuid.uuid4()}", headers=_ORIGIN)
    assert allowed.status_code == 404, allowed.text
    assert allowed.json()["error"]["code"] == "RESOURCE_NOT_FOUND", allowed.text


def test_online_members_rejects_out_of_range_limit(
    client, db_engine, make_tenant, make_user, make_membership
):
    _login_actor(client, db_engine, make_tenant, make_user, make_membership)

    denied = client.get("/api/v1/online-members", params={"limit": 201}, headers=_ORIGIN)
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/online-members", params={"limit": 1}, headers=_ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_domains_list_rejects_out_of_range_limit(
    client, db_engine, make_tenant, make_user, make_membership
):
    _login_actor(client, db_engine, make_tenant, make_user, make_membership)

    denied = client.get("/api/v1/domains", params={"limit": 101}, headers=_ORIGIN)
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/domains", params={"limit": 1}, headers=_ORIGIN)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["page"]["limit"] == 1
