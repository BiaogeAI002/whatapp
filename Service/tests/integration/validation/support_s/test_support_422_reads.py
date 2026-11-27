"""422 负向覆盖：S 面三格（VALIDATION_FAILED）。

    GET    /support/members          ?limit=101      support_api.py:157-170（Query le=100）
    GET    /support/organizations    ?limit=101      support_api.py:172-186（Query le=100）
    DELETE /support-sessions/{id}    id=not-a-uuid   support_api.py:137-149（路径 UUID）

三格的 422 都发生在进入 handler 之前（FastAPI 请求校验）：

  · `dependencies=[Depends(S_SESSION)]` 是 `APIKeyCookie(auto_error=False)`，本身不抛 401；
    401 来自 handler 里的 `_support_actor`，排在请求校验之后。
  · 两个读路由的权限面在 `_registry_read`（支持会话 `allowed_actions` 必须含
    `members.read` / `organizations.read`），DELETE 的 CSRF 门（`check_csrf`）也在
    handler 体内、请求校验之后——非法形状先落 422。
  · S 会话不是登录得来的：P 先签 `POST /tenants/{tenant_id}/support-sessions`
    （platform.support.request 门 + Origin/CSRF），响应同时下发独立 `wa_support_session`
    Cookie。本文件的 `_open_s_session` 走完整签发链。

正向对照：GET limit=1 → 200；DELETE 自身会话 → 204（S 只能退自身，ID 不匹配会 403，
所以正证用刚签发的那个 ID）。
"""

from support_fixtures import p_login

_ORIGIN = {"Origin": "http://testserver"}
_SCOPE = '{"connection_ids": ["c1"]}'
_BAD_UUID = "not-a-uuid"


def _write_headers(csrf: str) -> dict:
    return {**_ORIGIN, "X-CSRF-Token": csrf}


def _open_s_session(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
) -> dict:
    p_csrf, _user, p_member_id, _secret = p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        allowed_actions=["members.read", "organizations.read"],
        resource_scope=_SCOPE,
    )
    created = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-sessions",
        json={"grant_id": grant["id"]},
        headers=_write_headers(p_csrf),
    )
    assert created.status_code == 201, created.text
    s_id = created.json()["data"]["support_session_id"]
    s_csrf = client.get("/api/v1/support-auth/csrf").json()["data"]["token"]
    return {"tenant": tenant, "grant": grant, "support_session_id": s_id, "csrf": s_csrf}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED", error
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def test_support_members_rejects_out_of_range_limit(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    _open_s_session(
        client,
        db_engine,
        make_tenant,
        make_user,
        make_platform_membership,
        make_support_grant,
        mfa_keyring,
    )

    denied = client.get("/api/v1/support/members", params={"limit": 101})
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/support/members", params={"limit": 1})
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["page"]["limit"] == 1


def test_support_organizations_rejects_out_of_range_limit(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    _open_s_session(
        client,
        db_engine,
        make_tenant,
        make_user,
        make_platform_membership,
        make_support_grant,
        mfa_keyring,
    )

    denied = client.get("/api/v1/support/organizations", params={"limit": 101})
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/support/organizations", params={"limit": 1})
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["page"]["limit"] == 1


def test_support_session_delete_rejects_non_uuid_id(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    session = _open_s_session(
        client,
        db_engine,
        make_tenant,
        make_user,
        make_platform_membership,
        make_support_grant,
        mfa_keyring,
    )

    denied = client.delete(
        f"/api/v1/support-sessions/{_BAD_UUID}", headers=_write_headers(session["csrf"])
    )
    _assert_validation(denied, "id")

    allowed = client.delete(
        f"/api/v1/support-sessions/{session['support_session_id']}",
        headers=_write_headers(session["csrf"]),
    )
    assert allowed.status_code == 204, allowed.text
