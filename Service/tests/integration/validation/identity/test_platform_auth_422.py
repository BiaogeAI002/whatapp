"""422 负向覆盖：platform-auth 平台登录面四格 —— 请求参数校验失败（VALIDATION_FAILED）。

    POST /platform-auth/login                           body password 空串（min_length=1）
    POST /platform-auth/mfa/enrollments                 body enrollment_challenge_id 非 UUID
    POST /platform-auth/mfa/enrollments/{id}/confirm    路径 enrollment_id 非 UUID
    POST /platform-auth/mfa/verify                      body code 过短（min_length=6）

四格都是**会话前流程**：这三条路由没有 `dependencies=[Depends(P_SESSION)]`，handler 第一句
才是 `same_origin`（platform_api.py:66/92/157/186），所以非法形状先于 Origin/CSRF/凭据判定，
拿到 422 不需要任何 Cookie，也不该被 403/401 抢走。

正向对照全走真流程：login → 202（`challenge_kind=enrollment`，未绑 MFA）、enrollments → 201、
confirm → 204、verify → 200 并下发 `wa_platform_session`。
"""

import sys
import uuid
from pathlib import Path

# 测试目录无 __init__.py：identity 目录不在 sys.path 时，被复用模块里的
# `from totp_helpers import ...` 无法解析（pytest 只插入当前测试文件自己的根目录）。
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "identity"))

from totp_helpers import _totp_now  # noqa: E402

from tests.integration.identity.test_403_platform_mfa_origin import (  # noqa: E402
    ORIGIN,
    PASSWORD,
    _bound_admin,
    _new_admin,
    _secret_of,
    _start_enrollment,
)

_BAD_UUID = "not-a-uuid"


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def test_platform_login_rejects_empty_password(client, seeded_platform_admin_role):
    _new_admin()

    denied = client.post(
        "/api/v1/platform-auth/login",
        json={"email": "ops@synth.cn", "password": ""},
        headers=ORIGIN,
    )
    _assert_validation(denied, "password")

    allowed = client.post(
        "/api/v1/platform-auth/login",
        json={"email": "ops@synth.cn", "password": PASSWORD},
        headers=ORIGIN,
    )
    assert allowed.status_code == 202, allowed.text
    assert allowed.json()["data"]["challenge_kind"] == "enrollment"


def test_platform_enrollment_start_rejects_non_uuid_challenge_id(
    client, seeded_platform_admin_role
):
    admin = _new_admin()

    denied = client.post(
        "/api/v1/platform-auth/mfa/enrollments",
        json={"enrollment_challenge_id": _BAD_UUID},
        headers=ORIGIN,
    )
    _assert_validation(denied, "enrollment_challenge_id")

    # 模型校验器那一层也留一条：两个都用/都不用都不合法，形状检查先于业务
    both = client.post(
        "/api/v1/platform-auth/mfa/enrollments",
        json={
            "enrollment_challenge_id": admin["enrollment_challenge_id"],
            "challenge_id": str(uuid.uuid4()),
        },
        headers=ORIGIN,
    )
    assert both.status_code == 422, both.text
    assert both.json()["error"]["code"] == "VALIDATION_FAILED"

    allowed = _start_enrollment(client, admin["enrollment_challenge_id"], ORIGIN)
    assert allowed.status_code == 201, allowed.text
    assert _secret_of(allowed)


def test_platform_enrollment_confirm_rejects_non_uuid_enrollment_id(
    client, seeded_platform_admin_role
):
    admin = _new_admin()
    started = _start_enrollment(client, admin["enrollment_challenge_id"], ORIGIN)
    assert started.status_code == 201, started.text
    secret = _secret_of(started)

    denied = client.post(
        f"/api/v1/platform-auth/mfa/enrollments/{_BAD_UUID}/confirm",
        json={"code": _totp_now(secret)},
        headers=ORIGIN,
    )
    _assert_validation(denied, "enrollment_id")

    allowed = client.post(
        f"/api/v1/platform-auth/mfa/enrollments/{admin['enrollment_challenge_id']}/confirm",
        json={"code": _totp_now(secret)},
        headers=ORIGIN,
    )
    assert allowed.status_code == 204, allowed.text


def test_platform_mfa_verify_rejects_short_code(client, seeded_platform_admin_role):
    secret = _bound_admin(client)
    login = client.post(
        "/api/v1/platform-auth/login",
        json={"email": "ops@synth.cn", "password": PASSWORD},
        headers=ORIGIN,
    )
    assert login.status_code == 202, login.text
    challenge_id = login.json()["data"]["challenge_id"]
    assert challenge_id

    denied = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": "123"},
        headers=ORIGIN,
    )
    _assert_validation(denied, "code")

    allowed = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": _totp_now(secret)},
        headers=ORIGIN,
    )
    assert allowed.status_code == 200, allowed.text
    assert "wa_platform_session" in allowed.cookies
