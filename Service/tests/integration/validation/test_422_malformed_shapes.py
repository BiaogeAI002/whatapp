"""422 负向覆盖：跨 3 模块的「请求形状」五格（VALIDATION_FAILED）。

    GET  /keyword-hits                          ?rule_id=not-a-uuid       keywords/api.py:243
    GET  /keyword-scans/{id}                    id=not-a-uuid             keywords/api.py:333
    GET  /message-templates/{id}                id=not-a-uuid             mt/api.py:90
    POST /message-templates/sync                body {} 缺 connection_id  mt/schemas.py:25
    GET  /members/invitations/{invitation_id}   invitation_id=not-a-uuid  identity/api.py:793

五格的 422 都发生在进入 handler 之前（FastAPI 请求校验阶段）：

  · `dependencies=[Depends(M_SESSION)]` 是 `APIKeyCookie(auto_error=False)`，本身不抛 401；
    401 来自 handler 体内的 `_actor`。校验排在 handler 之前，所以形状非法时先落 422。
  · 权限门都在 handler 体内、排在请求校验之后：`keyword_hits.read`（keywords/api.py:253）、
    `keyword_scan.run`（:335）、`message_templates.read`（message_templates/api.py:91）、
    `members.invite`（identity/api.py:795）。
  · sync 是 mutation 端点：`_member_context(..., mutation=True)` 的顺序是
    `_actor` → `_require_permission` → `check_csrf`（message_templates/api.py:41-44），
    权限门仍排在请求校验之后——非法 body 先落 422，不会撞 403/CSRF。

负向 actor 是同租户**零权限成员**（登录 200 直接发会话，不走 MFA）。这样每格的正向对照
（合法 UUID / 合法 body）稳定拿到 **403 权限门**：证明合法形状确实过了校验、停在了下一道门，
而 422 不是「被 401/403 拦住」换来的。
"""

import uuid

from app.modules.identity import security as sec

_ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "shape422-password-123"
_BAD_UUID = "not-a-uuid"


def _login_zero_permission_actor(
    client, make_tenant, make_user, make_membership
) -> dict:
    tenant = make_tenant()
    user = make_user(password_hash=sec.hash_password(_PASSWORD))
    login_name = f"shape422-{uuid.uuid4().hex[:8]}"
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name=login_name,
        display_name=login_name,
        status="active",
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


def _assert_permission_gate(response) -> None:
    """合法形状应停在本批 actor 的权限门上：403 FORBIDDEN（不是 422/401）。"""
    assert response.status_code == 403, response.text
    error = response.json()["error"]
    assert error["code"] == "FORBIDDEN", error


def test_keyword_hits_rejects_non_uuid_rule_id(
    client, make_tenant, make_user, make_membership
):
    _login_zero_permission_actor(client, make_tenant, make_user, make_membership)

    denied = client.get(
        "/api/v1/keyword-hits", params={"rule_id": _BAD_UUID}, headers=_ORIGIN
    )
    _assert_validation(denied, "rule_id")

    allowed = client.get(
        "/api/v1/keyword-hits", params={"rule_id": str(uuid.uuid4())}, headers=_ORIGIN
    )
    _assert_permission_gate(allowed)


def test_keyword_scan_detail_rejects_non_uuid_id(
    client, make_tenant, make_user, make_membership
):
    _login_zero_permission_actor(client, make_tenant, make_user, make_membership)

    denied = client.get(f"/api/v1/keyword-scans/{_BAD_UUID}", headers=_ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/keyword-scans/{uuid.uuid4()}", headers=_ORIGIN)
    _assert_permission_gate(allowed)


def test_message_template_detail_rejects_non_uuid_id(
    client, make_tenant, make_user, make_membership
):
    _login_zero_permission_actor(client, make_tenant, make_user, make_membership)

    denied = client.get(f"/api/v1/message-templates/{_BAD_UUID}", headers=_ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/message-templates/{uuid.uuid4()}", headers=_ORIGIN)
    _assert_permission_gate(allowed)


def test_message_template_sync_rejects_missing_connection_id(
    client, make_tenant, make_user, make_membership
):
    _login_zero_permission_actor(client, make_tenant, make_user, make_membership)

    denied = client.post("/api/v1/message-templates/sync", json={}, headers=_ORIGIN)
    _assert_validation(denied, "connection_id")

    allowed = client.post(
        "/api/v1/message-templates/sync",
        json={"connection_id": str(uuid.uuid4())},
        headers=_ORIGIN,
    )
    _assert_permission_gate(allowed)


def test_member_invitation_detail_rejects_non_uuid_invitation_id(
    client, make_tenant, make_user, make_membership
):
    _login_zero_permission_actor(client, make_tenant, make_user, make_membership)

    denied = client.get(f"/api/v1/members/invitations/{_BAD_UUID}", headers=_ORIGIN)
    _assert_validation(denied, "invitation_id")

    allowed = client.get(
        f"/api/v1/members/invitations/{uuid.uuid4()}", headers=_ORIGIN
    )
    _assert_permission_gate(allowed)
