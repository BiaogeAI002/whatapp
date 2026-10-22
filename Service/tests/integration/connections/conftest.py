"""T03 API skeleton fixtures: tenant member login with explicit permission codes."""

import uuid
from datetime import UTC, datetime

import pyotp
import pytest
from sqlalchemy import text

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
    db_engine, tenant_id: str, *, name: str, codes: tuple[str, ...], member_id: str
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
                "m": member_id,
                "r": role_id,
            },
        )


@pytest.fixture()
def seed_operator(client, db_engine, make_tenant, make_user, mfa_keyring):
    def _seed(*, codes: tuple[str, ...]):
        tenant = make_tenant()
        user_id = str(uuid.uuid4())
        needs_mfa = bool(set(codes) & sec.ADMIN_PERMISSIONS)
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
            db_engine, tenant["id"], user_id, login_name="t03admin", now=user["created_at"]
        )
        if codes:
            _seed_role(
                db_engine,
                tenant["id"],
                name="t03-role",
                codes=codes,
                member_id=member_id,
            )
        login = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": tenant["code"],
                "username": "t03admin",
                "password": "correct-password-123",
            },
            headers=_ORIGIN,
        )
        assert login.status_code == 200, login.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return tenant, csrf

    return _seed
