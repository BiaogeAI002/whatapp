"""F21.01-A tenant audit query fixtures."""

import json
import uuid
from datetime import UTC, datetime

import pyotp
import pytest
from sqlalchemy import text

from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "audit-query-password-123"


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
                "name": f"audit-{uuid.uuid4().hex[:8]}",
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


def _insert_audit(
    db_engine,
    *,
    tenant_id: str,
    actor_id: str,
    row_id: str,
    created_at: datetime,
    action: str,
    result: str,
    resource_id: str | None = None,
    redacted_diff: dict | None = None,
) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO audit_logs "
                "(tenant_id,actor_id,actor_type,action,resource_type,resource_id,result,"
                "trace_id,redacted_diff,id,created_at) VALUES "
                "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:actor,'-','')),"
                "'member',:action,'support_access_request',"
                "UNHEX(REPLACE(:resource,'-','')),:result,:trace,:diff,"
                "UNHEX(REPLACE(:id,'-','')),:created)"
            ),
            {
                "tenant": tenant_id,
                "actor": actor_id,
                "action": action,
                "resource": resource_id,
                "result": result,
                "trace": f"trace-{row_id[-8:]}",
                "diff": json.dumps(redacted_diff, ensure_ascii=False)
                if redacted_diff is not None
                else None,
                "id": row_id,
                "created": created_at,
            },
        )


@pytest.fixture()
def audit_setup(
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
):
    tenant = make_tenant()
    other_tenant = make_tenant()

    def make_actor(
        actor_tenant: dict,
        login_name: str,
        codes: tuple[str, ...],
    ) -> dict:
        user_id = str(uuid.uuid4())
        secret = pyotp.random_base32() if "audit.read" in codes else None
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
        "reader": make_actor(tenant, "audit-reader", ("audit.read",)),
        "no_permission": make_actor(tenant, "audit-denied", ()),
        "other_reader": make_actor(
            other_tenant,
            "audit-other-reader",
            ("audit.read",),
        ),
    }

    base = datetime(2026, 10, 20, 10, 0, tzinfo=UTC).replace(tzinfo=None)
    rows = {
        "same_time_low": "40000000-0000-4000-8000-000000000001",
        "same_time_high": "40000000-0000-4000-8000-000000000002",
        "approval": "40000000-0000-4000-8000-000000000003",
        "failure": "40000000-0000-4000-8000-000000000004",
        "legacy_secret": "40000000-0000-4000-8000-000000000005",
        "other": "40000000-0000-4000-8000-000000000006",
    }
    _insert_audit(
        db_engine,
        tenant_id=tenant["id"],
        actor_id=actors["reader"]["member_id"],
        row_id=rows["same_time_low"],
        created_at=base,
        action="member.update",
        result="success",
        resource_id="41000000-0000-4000-8000-000000000001",
        redacted_diff={"changed": ["display_name"]},
    )
    _insert_audit(
        db_engine,
        tenant_id=tenant["id"],
        actor_id=actors["reader"]["member_id"],
        row_id=rows["same_time_high"],
        created_at=base,
        action="member.update",
        result="failure",
        resource_id=None,
        redacted_diff={"error_code": "VERSION_CONFLICT"},
    )
    _insert_audit(
        db_engine,
        tenant_id=tenant["id"],
        actor_id=actors["reader"]["member_id"],
        row_id=rows["approval"],
        created_at=base.replace(hour=11),
        action="support_access.approve",
        result="success",
        resource_id="41000000-0000-4000-8000-000000000003",
        redacted_diff={
            "decision": {"from": "pending", "to": "approved"},
            "allowed_actions": ["members.read"],
        },
    )
    _insert_audit(
        db_engine,
        tenant_id=tenant["id"],
        actor_id=actors["reader"]["member_id"],
        row_id=rows["failure"],
        created_at=base.replace(hour=12),
        action="role.update",
        result="failure",
        resource_id="41000000-0000-4000-8000-000000000004",
        redacted_diff={"error_code": "ROLE_IN_USE"},
    )
    _insert_audit(
        db_engine,
        tenant_id=tenant["id"],
        actor_id=actors["reader"]["member_id"],
        row_id=rows["legacy_secret"],
        created_at=base.replace(hour=13),
        action="support_access.approve",
        result="success",
        resource_id="41000000-0000-4000-8000-000000000005",
        redacted_diff={
            "safe": "visible",
            "token": "provider-secret-token",
            "nested": {
                "cookie": "provider-secret-cookie",
                "authorization": "provider-secret-auth",
            },
        },
    )
    _insert_audit(
        db_engine,
        tenant_id=other_tenant["id"],
        actor_id=actors["other_reader"]["member_id"],
        row_id=rows["other"],
        created_at=base.replace(hour=11),
        action="support_access.approve",
        result="success",
        resource_id="41000000-0000-4000-8000-000000000006",
        redacted_diff={"tenant": "other"},
    )

    return {
        "tenant": tenant,
        "other_tenant": other_tenant,
        "actors": actors,
        "rows": rows,
        "base": base,
        "db_engine": db_engine,
    }


@pytest.fixture()
def switch_audit_actor(client, audit_setup):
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
