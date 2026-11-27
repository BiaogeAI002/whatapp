"""422 负向覆盖：消息三格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET  /message-attachments                 ?limit=101（query 上限）
    GET  /messages/{id}                       id 非 UUID
    POST /messages/{id}/attachment-tickets    id 非 UUID

`/message-attachments` 走 M 会话 + `messages.send`；`/messages/{id}` 与附件票据走
`resolve_message_reader`（M 会话 + `messages.read`）与 `_guard`。鉴权都在依赖/handler
里，路径与 query 校验排在它们之后；负向都带合法会话，正向用同一类 actor。
正向对照：列表 200；消息详情与附件票据「合法 UUID 不存在」→ 404。
"""

import sys
import uuid
from pathlib import Path

# 测试目录无 __init__.py：identity 目录不在 sys.path 时，被复用模块里的
# `from totp_helpers import ...` 无法解析（pytest 只插入当前测试文件自己的根目录）。
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "identity"))

from tests.integration.identity.test_platform_tenants import (  # noqa: E402
    _m_login,
    _write_headers,
)

_BAD_UUID = "not-a-uuid"
_CODES = ("messages.read", "messages.send")


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _assert_not_found(response) -> None:
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND", response.text


def test_message_attachments_list_rejects_out_of_range_limit(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _m_login(client, db_engine, make_tenant, make_user, mfa_keyring, codes=_CODES)

    denied = client.get("/api/v1/message-attachments", params={"limit": 101})
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/message-attachments", params={"limit": 1})
    assert allowed.status_code == 200, allowed.text


def test_message_detail_rejects_non_uuid_id(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _m_login(client, db_engine, make_tenant, make_user, mfa_keyring, codes=_CODES)

    denied = client.get(f"/api/v1/messages/{_BAD_UUID}")
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/messages/{uuid.uuid4()}")
    _assert_not_found(allowed)


def test_message_attachment_ticket_rejects_non_uuid_id(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, csrf = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring, codes=_CODES
    )

    # 负向也带齐 Origin/CSRF：否则放宽 id 校验后 RED 会先撞 CSRF 门（403）。
    denied = client.post(
        f"/api/v1/messages/{_BAD_UUID}/attachment-tickets",
        headers=_write_headers(csrf),
    )
    _assert_validation(denied, "id")

    allowed = client.post(
        f"/api/v1/messages/{uuid.uuid4()}/attachment-tickets",
        headers=_write_headers(csrf),
    )
    _assert_not_found(allowed)
