"""F20.03-A announcement API fixtures."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
ANNOUNCEMENT_PERMISSIONS = ("announcements.read", "announcements.write")


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_role(
    db_engine,
    tenant_id: str,
    *,
    member_id: str,
    codes: tuple[str, ...],
) -> None:
    timestamp = _now()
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
                "name": f"announcement-{uuid.uuid4().hex[:8]}",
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
def announcement_setup(
    db_engine,
    make_tenant,
    make_organization,
    make_user,
    make_membership,
):
    tenant = make_tenant()
    other_tenant = make_tenant()
    org_a = make_organization(tenant_id=tenant["id"], name="公告客服部")
    org_b = make_organization(
        tenant_id=tenant["id"],
        parent_id=org_a["id"],
        name="公告运营部",
    )
    disabled_org = make_organization(
        tenant_id=tenant["id"],
        parent_id=org_a["id"],
        name="公告停用组织",
        enabled=False,
    )
    other_org = make_organization(
        tenant_id=other_tenant["id"],
        name="其他租户组织",
    )

    def make_actor(
        actor_tenant: dict,
        login_name: str,
        codes: tuple[str, ...],
    ) -> dict:
        user = make_user(password_hash=sec.hash_password("announcement-password-123"))
        member = make_membership(
            tenant_id=actor_tenant["id"],
            user_id=user["id"],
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
            "login_name": login_name,
        }

    actors = {
        "writer": make_actor(
            tenant,
            "announcement-writer",
            ANNOUNCEMENT_PERMISSIONS,
        ),
        "reader": make_actor(
            tenant,
            "announcement-reader",
            ("announcements.read",),
        ),
        "no_permission": make_actor(
            tenant,
            "announcement-denied",
            (),
        ),
        "other_writer": make_actor(
            other_tenant,
            "announcement-other-writer",
            ANNOUNCEMENT_PERMISSIONS,
        ),
    }

    return {
        "tenant": tenant,
        "other_tenant": other_tenant,
        "org_a": org_a,
        "org_b": org_b,
        "disabled_org": disabled_org,
        "other_org": other_org,
        "actors": actors,
        "db_engine": db_engine,
    }


@pytest.fixture()
def switch_actor(client, announcement_setup):
    def _switch(actor: dict) -> dict:
        client.cookies.clear()
        response = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": actor["tenant"]["code"],
                "username": actor["login_name"],
                "password": "announcement-password-123",
            },
            headers=ORIGIN,
        )
        assert response.status_code == 200, response.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return {**actor, "csrf": csrf}

    return _switch
