"""F17.01-A quota read fixtures: member login with explicit permission codes."""

import uuid
from datetime import UTC, datetime

import pyotp
import pytest
from sqlalchemy import text

from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "quota-read-password-123"


def _seed_role(
    db_engine,
    tenant_id: str,
    *,
    member_id: str,
    codes: tuple[str, ...],
) -> None:
    if not codes:
        return
    timestamp = datetime.now(UTC).replace(tzinfo=None)
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles "
                "(tenant_id,id,created_at,updated_at,version,name,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:role,'-','')),:now,:now,1,:name,1)"
            ),
            {
                "tenant": tenant_id,
                "role": role_id,
                "now": timestamp,
                "name": f"quota-{uuid.uuid4().hex[:8]}",
            },
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions "
                    "(tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    "UNHEX(REPLACE(:role,'-','')),:code)"
                ),
                {
                    "tenant": tenant_id,
                    "id": str(uuid.uuid4()),
                    "now": timestamp,
                    "role": role_id,
                    "code": code,
                },
            )
        connection.execute(
            text(
                "INSERT INTO member_roles "
                "(tenant_id,id,created_at,updated_at,version,membership_id,role_id) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:role,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": str(uuid.uuid4()),
                "now": timestamp,
                "member": member_id,
                "role": role_id,
            },
        )


@pytest.fixture()
def quota_setup(
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
):
    tenant = make_tenant()
    other_tenant = make_tenant()

    def make_actor(actor_tenant: dict, login_name: str, codes: tuple[str, ...]) -> dict:
        user_id = str(uuid.uuid4())
        # usage.read 属 ADMIN_PERMISSIONS：持码成员登录必须 MFA。
        secret = pyotp.random_base32() if "usage.read" in codes else None
        user = make_user(
            id=user_id,
            password_hash=sec.hash_password(PASSWORD),
            mfa_secret_ref=(
                mfa_keyring.encrypt(secret, context=f"user-mfa:{user_id}")
                if secret is not None
                else None
            ),
        )
        member = make_membership(
            tenant_id=actor_tenant["id"],
            user_id=user["id"],
            login_name=login_name,
            display_name=login_name,
            status="active",
        )
        _seed_role(
            db_engine,
            actor_tenant["id"],
            member_id=member["id"],
            codes=codes,
        )
        return {
            "tenant": actor_tenant,
            "member_id": member["id"],
            "login_name": login_name,
            "secret": secret,
        }

    actors = {
        "reader": make_actor(tenant, "quota-reader", ("usage.read",)),
        "no_permission": make_actor(tenant, "quota-denied", ()),
        "other_reader": make_actor(other_tenant, "quota-other-reader", ("usage.read",)),
    }
    return {
        "tenant": tenant,
        "other_tenant": other_tenant,
        "actors": actors,
        "db_engine": db_engine,
    }


@pytest.fixture()
def switch_quota_actor(client, quota_setup):
    def _switch(actor: dict) -> dict:
        client.cookies.clear()
        response = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": actor["tenant"]["code"],
                "username": actor["login_name"],
                "password": PASSWORD,
            },
            headers=ORIGIN,
        )
        if response.status_code == 202:
            assert actor["secret"] is not None
            verified = client.post(
                "/api/v1/auth/mfa/verify",
                json={
                    "challenge_id": response.json()["data"]["challenge_id"],
                    "code": pyotp.TOTP(actor["secret"]).now(),
                },
                headers=ORIGIN,
            )
            assert verified.status_code == 200, verified.text
        else:
            assert response.status_code == 200, response.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return {**actor, "csrf": csrf}

    return _switch
