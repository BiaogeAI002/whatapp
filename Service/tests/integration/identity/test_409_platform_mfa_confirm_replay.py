"""409 负向：platform-auth MFA 绑定确认的「挑战单次消费」（重放同一绑定挑战）。

覆盖 v9 缺口 `POST /platform-auth/mfa/enrollments/{id}/confirm` 的 409。真实抛点：

    identity/services/challenges.py:94-99（pending_challenge，label="绑定挑战"）
        if challenge.status == "consumed":
            raise ServiceError(sec.CHALLENGE_CONSUMED, "绑定挑战已被处理", status_code=409)

调用链：platform_api.py:180 confirm_enrollment → enrollment.confirm_enrollment:88
→ authentication.pending_challenge。首次确认成功时 enrollment.py:157-168 用
`UPDATE auth_challenges SET status='consumed' ...` 把挑战置为已消费；重放同一
`{enrollment_id}` 时会在 pending_challenge 的 consumed 分支直接 409，不会再走到
TOTP 校验（所以 401 不会抢在它前面）。

为什么这是**稳定构造**（不是竞态、不是直改库、不是 literal 守卫）：
  ① 状态由被测服务自己的 commit 写出（第一次 confirm 204 时落库），
  ② 重放只读这条已提交的状态，不依赖并发、不依赖 GET_LOCK、不需要 UPDATE 造数据，
  ③ 同一 admin/同一挑战/同一正确 TOTP 两次调用即复现，无时间窗口。

正控（同一用例内）：首次确认 204 且随后同一平台管理员登录转 202+MFA 挑战——
  证明 409 来自「挑战已消费」而不是绑定根本没生效或路由坏了。
本文件只断 status/error.code/error.message，不依赖 otpauth_uri 之外的展示细节。
"""

from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import text
from totp_helpers import _totp_now

from app.modules.identity.services.platform_admin import create_platform_admin

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "Passw0rd!123"
EMAIL = "replay-ops@synth.cn"

_BOOTSTRAP_ROLE_ID = "00000000-0000-4000-8000-000000000201"
_BOOTSTRAP_PERMISSIONS = (
    "platform.tenant.create",
    "platform.tenant.read",
    "platform.tenant.update",
    "platform.support.request",
    "platform.audit.read",
)


@pytest.fixture()
def seeded_platform_admin_role(clean_tables, db_engine):
    """clean_tables 连迁移种子一并清空：按迁移同款重建平台角色与权限。"""
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO platform_roles (id, created_at, updated_at, version, code,"
                " name, enabled) VALUES"
                " (UNHEX(REPLACE(:id,'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                " 'platform_admin', '平台管理员', 1)"
            ),
            {"id": _BOOTSTRAP_ROLE_ID},
        )
        for code in _BOOTSTRAP_PERMISSIONS:
            conn.execute(
                text(
                    "INSERT INTO platform_role_permissions (id, created_at, updated_at,"
                    " version, role_id, permission_code) VALUES"
                    " (UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                    " UNHEX(REPLACE(:id,'-','')), :code)"
                ),
                {"id": _BOOTSTRAP_ROLE_ID, "code": code},
            )
    return _BOOTSTRAP_ROLE_ID


def _secret_of(response) -> str:
    return parse_qs(urlparse(response.json()["data"]["otpauth_uri"]).query)["secret"][0]


def _bind_and_consume(client) -> tuple[str, str]:
    """真绑定一次（201 → 204），返回 (enrollment_id, 该挑战的 TOTP secret)。"""
    admin = create_platform_admin(EMAIL, "运维管理员", PASSWORD)
    enrollment_id = admin["enrollment_challenge_id"]
    started = client.post(
        "/api/v1/platform-auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_id},
        headers=ORIGIN,
    )
    assert started.status_code == 201, started.text
    secret = _secret_of(started)
    confirmed = client.post(
        f"/api/v1/platform-auth/mfa/enrollments/{enrollment_id}/confirm",
        json={"code": _totp_now(secret)},
        headers=ORIGIN,
    )
    assert confirmed.status_code == 204, confirmed.text
    return enrollment_id, secret


def test_platform_confirm_replay_same_challenge_is_409(
    client, seeded_platform_admin_role
):
    enrollment_id, secret = _bind_and_consume(client)

    # 正控①：绑定确实生效——同一管理员再登录进入 MFA 校验（202 + 新挑战），
    # 说明下面的 409 不是「绑定没落地」造成的。
    login = client.post(
        "/api/v1/platform-auth/login",
        json={"email": EMAIL, "password": PASSWORD},
        headers=ORIGIN,
    )
    assert login.status_code == 202, login.text
    assert login.json()["data"]["challenge_id"]

    # 负向：同一绑定挑战 + 同一正确 TOTP 重放 → 挑战已消费 409。
    replay = client.post(
        f"/api/v1/platform-auth/mfa/enrollments/{enrollment_id}/confirm",
        json={"code": _totp_now(secret)},
        headers=ORIGIN,
    )

    assert replay.status_code == 409, replay.text
    payload = replay.json()
    assert payload["error"]["code"] == "CHALLENGE_CONSUMED", payload
    assert payload["error"]["message"] == "绑定挑战已被处理", payload
    assert "data" not in payload, payload
