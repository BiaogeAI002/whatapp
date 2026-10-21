"""workspace 集成测试夹具：复用全局 client 工厂，成员/角色落库助手与 identity 域同构。"""

import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pyotp
import pytest
from sqlalchemy import text

_IDENTITY_DIR = Path(__file__).resolve().parents[1] / "identity"
if str(_IDENTITY_DIR) not in sys.path:
    sys.path.insert(0, str(_IDENTITY_DIR))

from totp_helpers import _totp_now  # noqa: E402

from app.modules.identity import security as sec

_ORIGIN = {"Origin": "http://testserver"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_member_row(
    db_engine, tenant_id: str, user_id: str, *, login_name: str, now: datetime
) -> str:
    member_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,"
                " login_name,display_name,status,authz_version)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,"
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,:display,'active',1)"
            ),
            {
                "tenant": tenant_id,
                "member": member_id,
                "user": user_id,
                "login_name": login_name,
                "display": login_name,
                "now": now,
            },
        )
    return member_id


def _seed_role(
    db_engine, tenant_id: str, *, name: str, codes: tuple[str, ...], bind_member_id: str
) -> None:
    now = _now()
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:r,'-','')),:now,:now,1,:name,1)"
            ),
            {"t": tenant_id, "r": role_id, "now": now, "name": name},
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions"
                    " (tenant_id,id,created_at,updated_at,version,role_id,permission_code)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    " UNHEX(REPLACE(:r,'-','')),:code)"
                ),
                {
                    "t": tenant_id,
                    "id": str(uuid.uuid4()),
                    "now": now,
                    "r": role_id,
                    "code": code,
                },
            )
        connection.execute(
            text(
                "INSERT INTO member_roles"
                " (tenant_id,id,created_at,updated_at,version,membership_id,role_id)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                " UNHEX(REPLACE(:m,'-','')),UNHEX(REPLACE(:r,'-','')))"
            ),
            {
                "t": tenant_id,
                "id": str(uuid.uuid4()),
                "now": now,
                "m": bind_member_id,
                "r": role_id,
            },
        )


@pytest.fixture()
def seed_operator(client, db_engine, make_tenant, make_user, mfa_keyring):
    """租户 + active 成员 + 登录：codes=() 得零权限成员，含管理码自动走 MFA 直登。"""

    def _seed(*, login_name: str = "wsadmin", codes: tuple[str, ...] = ("tenant.read",)):
        needs_mfa = bool(set(codes) & sec.ADMIN_PERMISSIONS)
        tenant = make_tenant()
        user_id = str(uuid.uuid4())
        mfa_secret = pyotp.random_base32() if needs_mfa else None
        mfa_ref = (
            mfa_keyring.encrypt(mfa_secret, context=f"user-mfa:{user_id}")
            if mfa_secret
            else None
        )
        user = make_user(
            id=user_id,
            password_hash=sec.hash_password("correct-password-123"),
            mfa_secret_ref=mfa_ref,
        )
        member_id = _seed_member_row(
            db_engine, tenant["id"], user_id, login_name=login_name, now=user["created_at"]
        )
        if codes:
            _seed_role(
                db_engine,
                tenant["id"],
                name=f"role-{login_name}",
                codes=codes,
                bind_member_id=member_id,
            )
        if mfa_secret:
            challenge = client.post(
                "/api/v1/auth/login",
                json={
                    "tenant_code": tenant["code"],
                    "username": login_name,
                    "password": "correct-password-123",
                },
                headers=_ORIGIN,
            )
            assert challenge.status_code == 202, challenge.text
            verified = client.post(
                "/api/v1/auth/mfa/verify",
                json={
                    "challenge_id": challenge.json()["data"]["challenge_id"],
                    "code": _totp_now(mfa_secret),
                },
                headers=_ORIGIN,
            )
            assert verified.status_code == 200, verified.text
        else:
            login = client.post(
                "/api/v1/auth/login",
                json={
                    "tenant_code": tenant["code"],
                    "username": login_name,
                    "password": "correct-password-123",
                },
                headers=_ORIGIN,
            )
            assert login.status_code == 200, login.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return tenant, csrf

    return _seed
