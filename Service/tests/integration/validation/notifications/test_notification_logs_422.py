"""422 负向覆盖：通知日志三格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET  /notification-logs               ?limit=101（query 上限；status 枚举另测）
    GET  /notification-logs/{id}          id 非 UUID
    POST /notification-logs/{id}/retry    id 非 UUID（先于 If-Match 428 / 幂等键 400）

三条路由都带 `dependencies=[Depends(M_SESSION)]`（notifications/api.py:30 起），它只负责
「没 Cookie → 401」；`notifications.read/retry` 权限门、CSRF、If-Match 都在 handler 内，
请求校验排在它们之前。负向与正向用同一类 actor，RED 才只反映形状门。

正向对照：列表 200；详情/重试「合法 UUID 不存在」→ 404（已过校验、进服务层）。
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
_CODES = ("notifications.read", "notifications.retry")


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _assert_not_found(response) -> None:
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND", response.text


def test_notification_logs_list_rejects_out_of_range_limit(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _m_login(client, db_engine, make_tenant, make_user, mfa_keyring, codes=_CODES)

    denied = client.get("/api/v1/notification-logs", params={"limit": 101})
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/notification-logs", params={"limit": 1})
    assert allowed.status_code == 200, allowed.text


def test_notification_log_detail_rejects_non_uuid_id(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _m_login(client, db_engine, make_tenant, make_user, mfa_keyring, codes=_CODES)

    denied = client.get(f"/api/v1/notification-logs/{_BAD_UUID}")
    _assert_validation(denied, "notification_id")

    allowed = client.get(f"/api/v1/notification-logs/{uuid.uuid4()}")
    _assert_not_found(allowed)


def test_notification_log_retry_rejects_non_uuid_id(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, csrf = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring, codes=_CODES
    )

    denied = client.post(
        f"/api/v1/notification-logs/{_BAD_UUID}/retry",
        headers={
            **_write_headers(csrf),
            "If-Match": '"1"',
            "Idempotency-Key": f"ntf422-{uuid.uuid4().hex}",
        },
    )
    _assert_validation(denied, "notification_id")

    allowed = client.post(
        f"/api/v1/notification-logs/{uuid.uuid4()}/retry",
        headers={
            **_write_headers(csrf),
            "If-Match": '"1"',
            "Idempotency-Key": f"ntf422-{uuid.uuid4().hex}",
        },
    )
    _assert_not_found(allowed)
