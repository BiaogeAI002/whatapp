"""support 面共享登录夹具：P 按码种入（MFA 即绑）、M 按码种入（user/secret 可复用）。

收敛 test_support_access/test_support_sessions/test_support_registry 三处重复的
`_seed_platform_role`/`_p_login`/`_m_login`（评审记账 13b）：本模块是三文件唯一
来源，签名取 test_support_access 的富版本——p_login 返回 (csrf, user, member_id,
secret)、m_login 返回 (tenant, csrf, member_id, user) 且支持 codes/tenant/user/
secret 复用（自批同人双面场景）。调用侧以 `as _p_login` 别名导入保持既有调用名。
"""

import uuid

import pyotp
from sqlalchemy import text as sql_text
from totp_helpers import _totp_now

from app.modules.identity import security as sec
from app.modules.identity.security import hash_password

_ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "correct-password-123"


def seed_platform_role(db_engine, role_code: str, permission_codes: tuple[str, ...]) -> str:
    role_id = str(uuid.uuid4())
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "INSERT INTO platform_roles (id, created_at, updated_at, version, code,"
                " name, enabled) VALUES"
                " (UNHEX(REPLACE(:id,'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                " :code, :code, 1)"
            ),
            {"id": role_id, "code": role_code},
        )
        for permission_code in permission_codes:
            conn.execute(
                sql_text(
                    "INSERT INTO platform_role_permissions (id, created_at, updated_at,"
                    " version, role_id, permission_code) VALUES"
                    " (UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                    " UNHEX(REPLACE(:id,'-','')), :code)"
                ),
                {"id": role_id, "code": permission_code},
            )
    return role_id


def p_login(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
    *,
    codes: tuple[str, ...] = ("platform.support.request",),
    password: str = _PASSWORD,
    user: dict | None = None,
    secret: str | None = None,
):
    """种平台成员+角色码并完成 P 登录；返回 (P CSRF, user 行, platform_member_id, TOTP 密钥)。

    user/secret 复用既有用户（P5 验收：同一自然人同时持有 M/P/S 三面会话，改密
    吊销才可跨面断言）——复用时 user 必须已带 mfa_secret_ref 且 secret 与其一致，
    password 须与 user 现存口令哈希匹配。"""
    if user is None:
        secret = pyotp.random_base32()
        user_id = str(uuid.uuid4())
        user = make_user(
            id=user_id,
            password_hash=hash_password(password),
            mfa_secret_ref=mfa_keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
        )
    else:
        assert secret is not None, "复用既有 user 必须同时提供其 TOTP 密钥"
    membership = make_platform_membership(user_id=user["id"])
    role_id = seed_platform_role(db_engine, f"prole-{uuid.uuid4().hex[:8]}", codes)
    with db_engine.begin() as conn:
        # 平台角色挂到成员：platform_permissions 经 platform_member_roles 取有效码
        conn.execute(
            sql_text(
                "INSERT INTO platform_member_roles (id, created_at, updated_at, version,"
                " platform_membership_id, role_id) VALUES"
                " (UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                " UNHEX(REPLACE(:m,'-','')), UNHEX(REPLACE(:r,'-','')))"
            ),
            {"m": membership["id"], "r": role_id},
        )
    challenge = client.post(
        "/api/v1/platform-auth/login",
        json={"email": user["email_normalized"], "password": password},
        headers=_ORIGIN,
    )
    assert challenge.status_code == 202, challenge.text
    verified = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={
            "challenge_id": challenge.json()["data"]["challenge_id"],
            "code": _totp_now(secret),
        },
        headers=_ORIGIN,
    )
    assert verified.status_code == 200, verified.text
    csrf = client.get("/api/v1/platform-auth/csrf").json()["data"]["token"]
    return csrf, user, membership["id"], secret


def m_login(
    client,
    db_engine,
    make_tenant,
    make_user,
    mfa_keyring,
    *,
    codes: tuple[str, ...] = ("support.requests.read",),
    tenant=None,
    login_name: str | None = None,
    user=None,
    secret: str | None = None,
    password: str = _PASSWORD,
):
    """种本租户成员+角色码并完成 M 登录；user/secret 复用既有用户（自批同人双面场景）。
    返回 (tenant, M CSRF, member_id, user 行)。"""
    needs_mfa = bool(set(codes) & sec.ADMIN_PERMISSIONS)
    if tenant is None:
        tenant = make_tenant()
    if user is None:
        user_id = str(uuid.uuid4())
        local_secret = pyotp.random_base32() if needs_mfa else None
        user = make_user(
            id=user_id,
            password_hash=hash_password(password),
            mfa_secret_ref=(
                mfa_keyring.encrypt(local_secret, context=f"user-mfa:{user_id}")
                if local_secret
                else None
            ),
        )
        secret = local_secret
    login_name = login_name or f"m{uuid.uuid4().hex[:8]}"
    member_id = str(uuid.uuid4())
    now = user["created_at"]
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,"
                " login_name,display_name,status,authz_version)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,"
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,'Support Approver','active',1)"
            ),
            {
                "tenant": tenant["id"],
                "member": member_id,
                "now": now,
                "user": user["id"],
                "login_name": login_name,
            },
        )
        if codes:
            role_id = str(uuid.uuid4())
            conn.execute(
                sql_text(
                    "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:r,'-','')),:now,:now,1,"
                    " :name,1)"
                ),
                {"t": tenant["id"], "r": role_id, "now": now, "name": f"role-{login_name}"},
            )
            conn.execute(
                sql_text(
                    "INSERT INTO role_permissions"
                    " (tenant_id,id,created_at,updated_at,version,role_id,permission_code)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    " UNHEX(REPLACE(:r,'-','')), :code)"
                ),
                [
                    {
                        "t": tenant["id"],
                        "id": str(uuid.uuid4()),
                        "now": now,
                        "r": role_id,
                        "code": code,
                    }
                    for code in codes
                ],
            )
            conn.execute(
                sql_text(
                    "INSERT INTO member_roles (tenant_id,id,created_at,updated_at,version,"
                    " membership_id,role_id)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:i,'-','')),:now,:now,1,"
                    " UNHEX(REPLACE(:m,'-','')), UNHEX(REPLACE(:r,'-','')))"
                ),
                {
                    "t": tenant["id"],
                    "i": str(uuid.uuid4()),
                    "now": now,
                    "m": member_id,
                    "r": role_id,
                },
            )
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": login_name,
            "password": password,
        },
        headers=_ORIGIN,
    )
    assert login.status_code in (200, 202), login.text
    if login.status_code == 202:
        assert secret is not None, "MFA 挑战需要 TOTP 密钥"
        verified = client.post(
            "/api/v1/auth/mfa/verify",
            json={
                "challenge_id": login.json()["data"]["challenge_id"],
                "code": _totp_now(secret),
            },
            headers=_ORIGIN,
        )
        assert verified.status_code == 200, verified.text
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    return tenant, csrf, member_id, user
