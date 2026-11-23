"""F19.01-A branding settings integration fixtures."""

import uuid
from datetime import UTC, datetime

import pyotp
import pytest
from sqlalchemy import text

from app import db
from app.modules.identity import security as sec
from app.modules.settings.service import initialize_namespace_defaults

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "settings-password-123"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_role(
    db_engine,
    tenant_id: str,
    member_id: str,
    codes: tuple[str, ...],
) -> None:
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
                "now": _now(),
                "name": f"settings-{uuid.uuid4().hex[:8]}",
            },
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions "
                    "(tenant_id,id,created_at,updated_at,version,role_id,"
                    "permission_code) VALUES "
                    "(UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    "UNHEX(REPLACE(:role,'-','')),:code)"
                ),
                {
                    "tenant": tenant_id,
                    "id": str(uuid.uuid4()),
                    "now": _now(),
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
                "UNHEX(REPLACE(:member,'-','')),"
                "UNHEX(REPLACE(:role,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": str(uuid.uuid4()),
                "now": _now(),
                "member": member_id,
                "role": role_id,
            },
        )


@pytest.fixture()
def settings_setup(
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
):
    tenant = make_tenant(name="品牌租户", description="品牌描述")
    other_tenant = make_tenant(name="其他租户", description=None)
    with db.session() as session:
        initialize_namespace_defaults(
            session,
            tenant["id"],
            tenant["name"],
            tenant["description"],
        )
        initialize_namespace_defaults(
            session,
            other_tenant["id"],
            other_tenant["name"],
            other_tenant["description"],
        )
        session.commit()

    def actor(actor_tenant, name: str, codes: tuple[str, ...]):
        user_id = str(uuid.uuid4())
        secret = pyotp.random_base32()
        user = make_user(
            id=user_id,
            password_hash=sec.hash_password(PASSWORD),
            mfa_secret_ref=mfa_keyring.encrypt(
                secret,
                context=f"user-mfa:{user_id}",
            ),
        )
        member = make_membership(
            tenant_id=actor_tenant["id"],
            user_id=user["id"],
            login_name=name,
            display_name=name,
            status="active",
        )
        _seed_role(db_engine, actor_tenant["id"], member["id"], codes)
        return {
            "tenant": actor_tenant,
            "member_id": member["id"],
            "login_name": name,
            "secret": secret,
        }

    return {
        "tenant": tenant,
        "other_tenant": other_tenant,
        "writer": actor(
            tenant,
            "settings-writer",
            ("settings.read", "settings.write"),
        ),
        "reader": actor(tenant, "settings-reader", ("settings.read",)),
        "denied": actor(tenant, "settings-denied", ()),
        "other_writer": actor(
            other_tenant,
            "settings-other-writer",
            ("settings.read", "settings.write"),
        ),
        "db_engine": db_engine,
    }


@pytest.fixture()
def switch_settings_actor(client, settings_setup):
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
