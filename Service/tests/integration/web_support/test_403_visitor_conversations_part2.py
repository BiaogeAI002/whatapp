"""403 负向覆盖：visitor-conversations 剩余五格
（transfer / resolve / messages / read / hide-before）。

403 来源同 part1：`app/modules/web_support/api.py:39 _require_permission(actor, permission)`。
本模块 `status_code=403` 字面量 0 行；归属不通过是 409（`当前成员不是会话负责人`）或 404。
四类里属 `perm`：反证换同租户、带该权限码的 actor，拿 2xx。

注：本文件的 403 断言同时校验 `message == "权限不足"`——**此处依赖用户可见文案，改文案时同步改这里**
（另两种 403 文案是 "CSRF 校验失败" 与 "Origin 校验失败"）；
写 op 的负向请求都带正确 CSRF 与 If-Match，
所以 403 只能是权限门。
"""

import uuid

from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "no-perm-password-123"


def _assert_permission_denied(response) -> None:
    assert response.status_code == 403, response.text
    error = response.json()["error"]
    assert error["code"] == "FORBIDDEN", error
    assert error["message"] == "权限不足", error
    assert error["details"] is None, error


def _headers(csrf: str, *, version: int | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _current_csrf(client) -> str:
    return client.get("/api/v1/auth/csrf").json()["data"]["token"]


def _no_permission_actor(client, setup, make_user, make_membership) -> dict:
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


def test_transfer_forbidden_without_assign_permission(client, web_support_setup):
    reader = web_support_setup["switch"](web_support_setup["actors"]["reader"])
    conversation_id = web_support_setup["conversations"][0]
    denied = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/transfer",
        json={"membership_id": web_support_setup["actors"]["member_b"]["member_id"]},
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
        f"/api/v1/visitor-conversations/{conversation_id}/transfer",
        json={"membership_id": web_support_setup["actors"]["member_b"]["member_id"]},
        headers=_headers(member_a["csrf"], version=claimed.json()["data"]["version"]),
    )
    assert allowed.status_code == 200, allowed.text
    assert (
        allowed.json()["data"]["assignee_id"]
        == web_support_setup["actors"]["member_b"]["member_id"]
    )


def test_resolve_forbidden_without_write_permission(client, web_support_setup):
    reader = web_support_setup["switch"](web_support_setup["actors"]["reader"])
    conversation_id = web_support_setup["conversations"][1]
    denied = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/resolve",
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
        f"/api/v1/visitor-conversations/{conversation_id}/resolve",
        headers=_headers(member_a["csrf"], version=claimed.json()["data"]["version"]),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["status"] == "resolved"


def test_create_message_forbidden_without_write_permission(client, web_support_setup):
    reader = web_support_setup["switch"](web_support_setup["actors"]["reader"])
    conversation_id = web_support_setup["conversations"][0]
    denied = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/messages",
        json={"client_message_id": str(uuid.uuid4()), "text": "无权发送"},
        headers=_headers(reader["csrf"]),
    )
    _assert_permission_denied(denied)

    member_a = web_support_setup["switch"](web_support_setup["actors"]["member_a"])
    claimed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers=_headers(member_a["csrf"], version=1),
    )
    assert claimed.status_code == 200, claimed.text
    allowed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/messages",
        json={"client_message_id": str(uuid.uuid4()), "text": "您好，请讲。"},
        headers=_headers(member_a["csrf"]),
    )
    assert allowed.status_code == 201, allowed.text


def test_mark_read_forbidden_without_read_permission(
    client, web_support_setup, make_user, make_membership
):
    no_perm = _no_permission_actor(client, web_support_setup, make_user, make_membership)
    conversation_id = web_support_setup["conversations"][0]
    denied = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/read",
        json={"message_id": web_support_setup["messages"][0]},
        headers=_headers(no_perm["csrf"]),
    )
    _assert_permission_denied(denied)

    web_support_setup["switch"](web_support_setup["actors"]["reader"])
    allowed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/read",
        json={"message_id": web_support_setup["messages"][0]},
        headers=_headers(_current_csrf(client)),
    )
    assert allowed.status_code == 200, allowed.text


def test_hide_before_forbidden_without_read_permission(
    client, web_support_setup, make_user, make_membership
):
    no_perm = _no_permission_actor(client, web_support_setup, make_user, make_membership)
    conversation_id = web_support_setup["conversations"][0]
    denied = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/hide-before",
        json={"message_id": web_support_setup["messages"][0]},
        headers=_headers(no_perm["csrf"]),
    )
    _assert_permission_denied(denied)

    reader = web_support_setup["switch"](web_support_setup["actors"]["reader"])
    allowed = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/hide-before",
        json={"message_id": web_support_setup["messages"][0]},
        headers=_headers(reader["csrf"]),
    )
    assert allowed.status_code == 204, allowed.text
