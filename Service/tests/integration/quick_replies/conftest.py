"""T06-A1 quick replies integration fixtures."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
QUICK_REPLY_PERMISSIONS = ("quick_replies.read", "quick_replies.write")


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_role(
    db_engine,
    tenant_id: str,
    *,
    member_id: str,
    codes: tuple[str, ...],
) -> None:
    now = _now()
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
                "now": now,
                "name": f"quick-reply-{uuid.uuid4().hex[:8]}",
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
                    "now": now,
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
                "now": now,
                "member": member_id,
                "role": role_id,
            },
        )


@pytest.fixture()
def quick_reply_setup(
    client,
    db_engine,
    make_tenant,
    make_organization,
    make_user,
    make_membership,
):
    tenant = make_tenant()
    other_tenant = make_tenant()
    org_a = make_organization(tenant_id=tenant["id"], name="客服一部")
    org_b = make_organization(
        tenant_id=tenant["id"],
        parent_id=org_a["id"],
        name="客服二部",
    )

    def make_actor(
        *,
        actor_tenant: dict,
        login_name: str,
        organization_id: str | None,
        codes: tuple[str, ...],
    ) -> dict:
        user = make_user(
            password_hash=sec.hash_password("quick-reply-password-123"),
        )
        member = make_membership(
            tenant_id=actor_tenant["id"],
            user_id=user["id"],
            organization_id=organization_id,
            login_name=login_name,
            display_name=login_name,
            status="active",
        )
        if codes:
            _seed_role(
                db_engine,
                actor_tenant["id"],
                member_id=member["id"],
                codes=codes,
            )
        return {
            "tenant": actor_tenant,
            "member_id": member["id"],
            "organization_id": organization_id,
            "login_name": login_name,
            "codes": codes,
        }

    actors = {
        "writer_a": make_actor(
            actor_tenant=tenant,
            login_name="quick-writer-a",
            organization_id=org_a["id"],
            codes=QUICK_REPLY_PERMISSIONS,
        ),
        "writer_b": make_actor(
            actor_tenant=tenant,
            login_name="quick-writer-b",
            organization_id=org_b["id"],
            codes=QUICK_REPLY_PERMISSIONS,
        ),
        "reader_a": make_actor(
            actor_tenant=tenant,
            login_name="quick-reader-a",
            organization_id=org_a["id"],
            codes=("quick_replies.read",),
        ),
        "public_writer": make_actor(
            actor_tenant=tenant,
            login_name="quick-public-writer",
            organization_id=None,
            codes=QUICK_REPLY_PERMISSIONS,
        ),
        "no_permission": make_actor(
            actor_tenant=tenant,
            login_name="quick-no-permission",
            organization_id=org_a["id"],
            codes=(),
        ),
        "other_tenant_writer": make_actor(
            actor_tenant=other_tenant,
            login_name="quick-other-writer",
            organization_id=None,
            codes=QUICK_REPLY_PERMISSIONS,
        ),
    }

    def switch(actor: dict) -> dict:
        actor_tenant = actor["tenant"]
        client.cookies.clear()
        response = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": actor_tenant["code"],
                "username": actor["login_name"],
                "password": "quick-reply-password-123",
            },
            headers=ORIGIN,
        )
        assert response.status_code == 200, response.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return {**actor, "csrf": csrf}

    return {
        "tenant": tenant,
        "org_a": org_a,
        "org_b": org_b,
        "actors": actors,
        "switch": switch,
    }
