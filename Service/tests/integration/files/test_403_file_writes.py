"""403 权限门：files 三格（perm 类，缺业务权限码即 403）。

门清单（§7.4，动手前逐道读过 handler，行号取本文件落地时的 main）：

  PUT  /api/v1/file-uploads/{token}      files/api.py:166-191
  POST /api/v1/files/{id}/complete       files/api.py:194-211
  GET  /api/v1/message-attachments       files/api.py:309-...（handler 体首行）
    三格 handler 第一句都是 `_guard(request, <code>, ...)`，其第一步
    `_require_permission(actor, code)`（identity/api.py:175-179）在 Origin/CSRF、
    If-Match 与一切查找**之前**：缺码即 403 + `FORBIDDEN` + 「权限不足」。
    两个 mutation 端点的 `check_csrf` 在权限门之后，所以负向用例带合法 Origin +
    会话 `X-CSRF-Token` 也不会改变结论——403 只可能来自缺码。

本文件绕开的门：
  * 401：负向 actor 是同租户的真实成员（登录 200，只是权限面里没有目标码），
    不是未认证请求；否则测到的是 401 而不是 403。
  * 422：`complete` 带合法 UUID 与 `{"sha256": <64 位小写 hex>}`；PUT 的 token/body
    是合法形状；`message-attachments` 不带受约束参数。
  * 404/409：目标资源真实（`ready_file_factory` 造的本租户文件）或故意选择
    不存在 id 的反证格，见各用例注释。

判据：403 + `code == "FORBIDDEN"` + `message == "权限不足"` + `details is None`；
三格各带正向对照（同端点、同请求、只换持码成员 → 不再是 403），确保 403 由缺码造成，
不是路径/形状/资源问题。

注：`GET /message-attachments` 的 403 在 `conversations/test_d11_message_attachment_library.py`
里已经断言过（`test_requires_messages_send`），但那条走 `URL = "/api/v1/message-attachments"`
模块常量 + 同文件 helper，静态扫描器追不到路径，因此仍记 MISSING。下面这格用字面路径
重写同一断言，让缺口真正可见；不是因为旧断言不存在。
"""

import hashlib
import uuid

from app.modules.identity import security as sec
from tests.integration.files.conftest import ORIGIN, _seed_role

PASSWORD = "file-password-123"
CSV_BODY = b"name,phone\nAlice,+8613800138000\n"
CSV_SHA256 = hashlib.sha256(CSV_BODY).hexdigest()
DENIED_MESSAGE = "权限不足"


def _login(client, tenant: dict, login_name: str) -> None:
    client.cookies.clear()
    response = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": login_name,
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    assert response.status_code == 200, response.text


def test_put_file_upload_without_files_write_is_forbidden(client, file_setup):
    """缺 `files.write` 的成员不能占上传凭据（即便 token 不存在，也应先被权限门挡住）。"""
    token = uuid.uuid4().hex
    reader = file_setup["switch"]("reader")  # 持 files.read，缺 files.write

    response = client.put(
        f"/api/v1/file-uploads/{token}",
        content=CSV_BODY,
        headers={**ORIGIN, "X-CSRF-Token": reader["csrf"], "Content-Type": "text/csv"},
    )
    assert response.status_code == 403, response.text
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["message"] == DENIED_MESSAGE, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：同端点、同 body、同请求头，只换成持 `files.write` 的成员 →
    # 越过权限门，落到「凭据无效」的 404 UPLOAD_TOKEN_INVALID（token 本就不存在）。
    admin = file_setup["switch"]("admin")
    allowed = client.put(
        f"/api/v1/file-uploads/{token}",
        content=CSV_BODY,
        headers={**ORIGIN, "X-CSRF-Token": admin["csrf"], "Content-Type": "text/csv"},
    )
    assert allowed.status_code == 404, allowed.text
    assert allowed.json()["error"]["code"] == "UPLOAD_TOKEN_INVALID", allowed.text


def test_complete_file_without_files_write_is_forbidden(
    client, file_setup, ready_file_factory
):
    """缺 `files.write` 的成员不能触发本租户真实文件的完成/扫描。"""
    file_id = ready_file_factory(status="ready")
    reader = file_setup["switch"]("reader")

    response = client.post(
        f"/api/v1/files/{file_id}/complete",
        json={"sha256": CSV_SHA256},
        headers={**ORIGIN, "X-CSRF-Token": reader["csrf"]},
    )
    assert response.status_code == 403, response.text
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["message"] == DENIED_MESSAGE, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：同一真实文件、同一 body、只换成 created_by 本人（持 files.write）→
    # 越过权限门，落到「ready 但已无扫描作业」的 409 STATE_CONFLICT。
    admin = file_setup["switch"]("admin")
    allowed = client.post(
        f"/api/v1/files/{file_id}/complete",
        json={"sha256": CSV_SHA256},
        headers={**ORIGIN, "X-CSRF-Token": admin["csrf"]},
    )
    assert allowed.status_code == 409, allowed.text
    assert allowed.json()["error"]["code"] == "STATE_CONFLICT", allowed.text


def test_message_attachments_without_messages_send_is_forbidden(
    client, file_setup, make_user, make_membership
):
    """附件历史列表要求 `messages.send`（不是 `files.read`）：零权限成员拿 403。"""
    file_setup["switch"]("no_permission")

    response = client.get("/api/v1/message-attachments")
    assert response.status_code == 403, response.text
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN", payload
    assert payload["error"]["message"] == DENIED_MESSAGE, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：同租户，只多一个 `messages.send` → 越过权限门，返回空列表 200。
    user = make_user(password_hash=sec.hash_password(PASSWORD))
    login_name = f"files-403-send-{uuid.uuid4().hex[:8]}"
    member = make_membership(
        tenant_id=file_setup["tenant"]["id"],
        user_id=user["id"],
        login_name=login_name,
        display_name=login_name,
        status="active",
    )
    _seed_role(
        file_setup["db_engine"],
        file_setup["tenant"]["id"],
        member_id=member["id"],
        codes=("messages.send",),
    )
    _login(client, file_setup["tenant"], login_name)
    allowed = client.get("/api/v1/message-attachments")
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"] == [], allowed.text
