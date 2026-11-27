"""403 负向覆盖：notification-logs 两格（GET 列表 / GET 详情）的权限门。

403 出处：`notifications/api.py` 两个 handler 第一句都是
`_require_permission(actor, "notifications.read")`（`identity/api.py:175-179`）：
缺码即 `FORBIDDEN` + `"权限不足"` + 403，判定先于资源查找——所以「无权者」
既拿不到列表，也拿不到详情（不会用 404 泄露某条通知是否存在）。

负向与正向对照在**同一租户、同一条真实 notification 上**做，只换 actor 的权限码：
这样 403 只可能来自权限门，排除了「租户隔离 404」「参数形状 422」的替代解释。

注：本文件的 403 断言校验 `message == "权限不足"`——**依赖用户可见文案，改文案时同步改这里**。
"""

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.models import MemberInvitation, MemberRole, Role, RolePermission, User
from app.modules.notifications.service import enqueue_notification

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "notification-403-password-123"
DENIED_MESSAGE = "权限不足"


def _actor(
    client,
    db_engine,
    make_user,
    make_membership,
    tenant: dict,
    *,
    permissions: tuple[str, ...],
) -> dict:
    """在给定租户里建一个成员并登录，返回 {tenant, member_id, csrf}。"""
    secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    make_user(
        id=user_id,
        email_normalized=f"notify403-{uuid.uuid4().hex[:8]}@example.com",
        password_hash=sec.hash_password(PASSWORD),
        mfa_secret_ref=None,
    )
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user_id,
        login_name=f"notify403-{uuid.uuid4().hex[:8]}",
        status="active",
    )
    with Session(db_engine) as session:
        user_row = session.get(User, user_id)
        assert user_row is not None
        user_row.mfa_secret_ref = SecretKeyring.from_settings(Settings(app_env="test")).encrypt(
            secret, context=f"user-mfa:{user_id}"
        )
        role = Role(tenant_id=tenant["id"], name=f"notify403-{uuid.uuid4().hex[:8]}", enabled=True)
        session.add(role)
        session.flush()
        for code in permissions:
            session.add(
                RolePermission(tenant_id=tenant["id"], role_id=role.id, permission_code=code)
            )
        session.add(
            MemberRole(tenant_id=tenant["id"], membership_id=member["id"], role_id=role.id)
        )
        session.commit()

    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": member["login_name"],
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    # 有权限码的成员（管理员语义）登录必过 MFA → 202 挑战；零权限成员当前实现直接发会话（200）。
    # 两种分支都要接住，否则负向格会卡在登录形状而不是权限门上。
    if login.status_code == 202:
        verified = client.post(
            "/api/v1/auth/mfa/verify",
            json={
                "challenge_id": login.json()["data"]["challenge_id"],
                "code": pyotp.TOTP(secret).now(),
            },
            headers=ORIGIN,
        )
        assert verified.status_code == 200, verified.text
    else:
        assert login.status_code == 200, login.text
    csrf = client.get("/api/v1/auth/csrf")
    assert csrf.status_code == 200
    return {"tenant": tenant, "member_id": member["id"], "csrf": csrf.json()["data"]["token"]}


def _seed_notification(db_engine, tenant_id: str) -> str:
    """落一条真实通知（failed/可重试），供详情格与正向对照使用。"""
    settings = Settings(app_env="test")
    capability_token = uuid.uuid4().hex
    with Session(db_engine) as session:
        delivery = enqueue_notification(
            session,
            tenant_id=tenant_id,
            kind="member_invitation",
            recipient="member@example.com",
            payload={
                "recipient": "member@example.com",
                "token": capability_token,
                "login_name": "new-member",
            },
            expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
            settings=settings,
        )
        session.add(
            MemberInvitation(
                tenant_id=tenant_id,
                email="member@example.com",
                login_name="new-member",
                role_ids=[],
                token_hash=sec.token_hash(capability_token),
                expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
            )
        )
        session.commit()
        return str(delivery["id"])


def _assert_permission_denied(response) -> None:
    assert response.status_code == 403, response.text
    error = response.json()["error"]
    assert error["code"] == "FORBIDDEN", error
    assert error["message"] == DENIED_MESSAGE, error
    assert error["details"] is None, error


def test_notification_log_list_requires_read_permission(
    client, db_engine, make_tenant, make_user, make_membership
):
    tenant = make_tenant()
    _seed_notification(db_engine, tenant["id"])
    limited = _actor(client, db_engine, make_user, make_membership, tenant, permissions=())

    denied = client.get("/api/v1/notification-logs", headers=ORIGIN)
    _assert_permission_denied(denied)

    # 反证：同租户换回带 notifications.read 的 actor，同一请求 → 200 且列表非空
    allowed = _actor(
        client, db_engine, make_user, make_membership, tenant, permissions=("notifications.read",)
    )
    listed = client.get("/api/v1/notification-logs", headers=ORIGIN)
    assert listed.status_code == 200, listed.text
    assert listed.json()["data"], listed.text
    assert limited["tenant"]["id"] == allowed["tenant"]["id"]


def test_notification_log_detail_requires_read_permission(
    client, db_engine, make_tenant, make_user, make_membership
):
    tenant = make_tenant()
    notification_id = _seed_notification(db_engine, tenant["id"])
    limited = _actor(client, db_engine, make_user, make_membership, tenant, permissions=())

    denied = client.get(f"/api/v1/notification-logs/{notification_id}", headers=ORIGIN)
    _assert_permission_denied(denied)

    # 反证：同租户、同一条通知、换回带权限的 actor → 200
    _actor(
        client, db_engine, make_user, make_membership, tenant, permissions=("notifications.read",)
    )
    detail = client.get(f"/api/v1/notification-logs/{notification_id}", headers=ORIGIN)
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["id"] == notification_id
    assert limited["member_id"]


def test_notification_log_order_probe_denies_unknown_id_before_lookup(
    client, db_engine, make_tenant, make_user, make_membership
):
    """判断顺序探针：同一个**不存在**的 UUID，无权限得 403、有权限得 404。

    前一格两格负向打的是真实通知 id，只能证明「无权者拿不到已有资源」；
    要证明「权限门先于资源查找」，必须让两道门都可能被触发：用不存在的目标。
    无权限 actor 若仍是 403（而不是 404），说明资源存在性根本没被查询；
    有权限 actor 得 404，说明查过了。这一对才是顺序证据。
    """
    tenant = make_tenant()
    absent_id = str(uuid.uuid4())

    _actor(client, db_engine, make_user, make_membership, tenant, permissions=())
    denied = client.get(f"/api/v1/notification-logs/{absent_id}", headers=ORIGIN)
    assert denied.status_code == 403, denied.text
    error = denied.json()["error"]
    assert error["code"] == "FORBIDDEN", error
    assert error["message"] == DENIED_MESSAGE, error

    _actor(
        client, db_engine, make_user, make_membership, tenant, permissions=("notifications.read",)
    )
    missing = client.get(f"/api/v1/notification-logs/{absent_id}", headers=ORIGIN)
    assert missing.status_code == 404, missing.text
    assert missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND", missing.text
