"""403 负向覆盖：visitor-conversations 五格（有效会话 + 缺该 op 的权限）。

每格的 403 来源都追到同一行：`app/modules/web_support/api.py:39`
`_require_permission(actor, permission)`（`_guard` 内，先 `_actor` → 401，再权限门 → 403）。
`grep -rn "status_code=403" app/modules/web_support/` = 0 行，所以本模块的 403
只可能是权限门，不是归属检查（跨租户读取在 service 层是 404）。
四类来源里属 `perm`：反证换同租户、带该权限码的 actor，拿 200。

注：本文件的 403 断言同时校验 `message == "权限不足"`——**此处依赖用户可见文案，改文案时同步改这里**
（另两种 403 文案是 "CSRF 校验失败" 与 "Origin 校验失败"）；构造法本身已把范围收窄到单一权限门。

写 op 的负向请求同样带正确 `X-CSRF-Token` 与 `If-Match`，这样一旦返回 403 就只能是权限门
（`csrf` 会落在 "CSRF 校验失败"，`origin` 会落在 "Origin 校验失败"，断言里按 message 区分）。
"""

import uuid

from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "no-perm-password-123"


def _assert_permission_denied(response) -> None:
    """断言 403 出自权限门，不是 csrf / origin / 归属检查。

    构造法本身已经把范围收窄：负向 actor 只差目标权限码，CSRF 与 If-Match 都按合法值给，
    所以 403 只可能来自 `_guard` 里的 `_require_permission`（归属不通过在本模块是 409/404）。
    `message == "权限不足"` 是第二道定位，但它依赖面向用户的文案：**改文案时同步改这里**
    （另两种文案分别是 "CSRF 校验失败" 与 "Origin 校验失败"）。
    """
    assert response.status_code == 403, response.text
    error = response.json()["error"]
    assert error["code"] == "FORBIDDEN", error
    # 精确到权限门：csrf 走 "CSRF 校验失败"，origin 走 "Origin 校验失败"
    assert error["message"] == "权限不足", error
    assert error["details"] is None, error


def _headers(csrf: str, *, version: int | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _no_permission_actor(client, setup, make_user, make_membership) -> dict:
    """有效会话但权限码为空：真实 `POST /auth/login`（断言 200），不是未登录。"""
    user = make_user(password_hash=sec.hash_password(PASSWORD))
    member = make_membership(
        tenant_id=setup["tenant"]["id"],
        user_id=user["id"],
        login_name=f"no-perm-{uuid.uuid4().hex[:6]}",
        display_name="no-perm",
        status="active",
    )
    client.cookies.clear()
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": setup["tenant"]["code"],
            "username": member["login_name"],
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    assert login.status_code == 200, login.text
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    return {"member_id": member["id"], "csrf": csrf}


def test_list_visitor_conversations_forbidden_without_read_permission(
    client, web_support_setup, make_user, make_membership
):
    no_perm = _no_permission_actor(client, web_support_setup, make_user, make_membership)
    denied = client.get("/api/v1/visitor-conversations", headers=ORIGIN)
    _assert_permission_denied(denied)

    reader = web_support_setup["switch"](web_support_setup["actors"]["reader"])
    allowed = client.get("/api/v1/visitor-conversations", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text
    assert len(allowed.json()["data"]) == 2
    assert reader["csrf"]


def test_visitor_conversation_detail_forbidden_without_read_permission(
    client, web_support_setup, make_user, make_membership
):
    no_perm = _no_permission_actor(client, web_support_setup, make_user, make_membership)
    conversation_id = web_support_setup["conversations"][0]
    denied = client.get(f"/api/v1/visitor-conversations/{conversation_id}", headers=ORIGIN)
    _assert_permission_denied(denied)

    web_support_setup["switch"](web_support_setup["actors"]["reader"])
    allowed = client.get(f"/api/v1/visitor-conversations/{conversation_id}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text
    assert no_perm["member_id"]


def test_visitor_messages_forbidden_without_read_permission(
    client, web_support_setup, make_user, make_membership
):
    no_perm = _no_permission_actor(client, web_support_setup, make_user, make_membership)
    conversation_id = web_support_setup["conversations"][0]
    denied = client.get(
        f"/api/v1/visitor-conversations/{conversation_id}/messages", headers=ORIGIN
    )
    _assert_permission_denied(denied)

    web_support_setup["switch"](web_support_setup["actors"]["reader"])
    allowed = client.get(
        f"/api/v1/visitor-conversations/{conversation_id}/messages", headers=ORIGIN
    )
    assert allowed.status_code == 200, allowed.text
    assert no_perm["member_id"]


def test_wait_conversation_forbidden_without_write_permission(client, web_support_setup):
    reader = web_support_setup["switch"](web_support_setup["actors"]["reader"])
    conversation_id = web_support_setup["conversations"][0]
    denied = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/wait",
        headers=_headers(reader["csrf"], version=1),
    )
    _assert_permission_denied(denied)

    member_a = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    # 反证要先让 member_a 成为负责人（wait/close 对非负责人是 409，不是本格要证的 403）
    claimed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers=_headers(member_a["csrf"], version=1),
    )
    assert claimed.status_code == 200, claimed.text
    allowed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/wait",
        headers=_headers(member_a["csrf"], version=claimed.json()["data"]["version"]),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["status"] == "waiting"


def test_close_conversation_forbidden_without_write_permission(client, web_support_setup):
    reader = web_support_setup["switch"](web_support_setup["actors"]["reader"])
    conversation_id = web_support_setup["conversations"][1]
    denied = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/close",
        headers=_headers(reader["csrf"], version=1),
    )
    _assert_permission_denied(denied)

    member_a = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    claimed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers=_headers(member_a["csrf"], version=1),
    )
    assert claimed.status_code == 200, claimed.text
    allowed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/close",
        headers=_headers(member_a["csrf"], version=claimed.json()["data"]["version"]),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["status"] == "closed"
