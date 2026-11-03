"""F21.01-F online members: tenant-scoped recent active sessions grouped per member."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.modules.identity.security import hash_password
from app.modules.identity.services import online_members


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _insert_session(
    conn,
    *,
    tenant_id: str,
    user_id: str,
    membership_id: str,
    status: str,
    expires_at: datetime,
    last_seen_at: datetime,
) -> None:
    conn.execute(
        text(
            "INSERT INTO auth_sessions "
            "(id, created_at, updated_at, version, tenant_id, user_id, membership_id,"
            " token_hash, status, expires_at, last_seen_at, authz_version, access_mode,"
            " mfa_verified) VALUES "
            "(UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
            " UNHEX(REPLACE(:tenant,'-','')), UNHEX(REPLACE(:user,'-','')),"
            " UNHEX(REPLACE(:member,'-','')), :token, :status, :expires, :last_seen,"
            " 1, 'normal', 0)"
        ),
        {
            "tenant": tenant_id,
            "user": user_id,
            "member": membership_id,
            "token": uuid.uuid4().hex + uuid.uuid4().hex,
            "status": status,
            "expires": expires_at,
            "last_seen": last_seen_at,
        },
    )


def test_online_members_groups_recent_active_sessions_and_drops_stale(
    make_tenant, make_membership, db_engine
):
    tenant = make_tenant()
    member_a = make_membership(
        tenant_id=tenant["id"], status="active", display_name="Alice"
    )
    member_b = make_membership(
        tenant_id=tenant["id"], status="active", display_name="Bob"
    )
    now = _now()
    with db_engine.begin() as conn:
        _insert_session(
            conn,
            tenant_id=tenant["id"],
            user_id=member_a["user_id"],
            membership_id=member_a["id"],
            status="active",
            expires_at=now + timedelta(hours=1),
            last_seen_at=now,
        )
        _insert_session(
            conn,
            tenant_id=tenant["id"],
            user_id=member_a["user_id"],
            membership_id=member_a["id"],
            status="active",
            expires_at=now + timedelta(hours=1),
            last_seen_at=now - timedelta(seconds=3),
        )
        _insert_session(
            conn,
            tenant_id=tenant["id"],
            user_id=member_b["user_id"],
            membership_id=member_b["id"],
            status="active",
            expires_at=now + timedelta(hours=1),
            last_seen_at=now - timedelta(minutes=6),
        )
        _insert_session(
            conn,
            tenant_id=tenant["id"],
            user_id=member_b["user_id"],
            membership_id=member_b["id"],
            status="revoked",
            expires_at=now + timedelta(hours=1),
            last_seen_at=now,
        )

    rows = online_members.list_online_members(tenant["id"], limit=10)
    assert len(rows) == 1
    assert rows[0]["id"] == member_a["id"]
    assert rows[0]["display_name"] == "Alice"
    assert rows[0]["session_count"] == 2


def test_online_members_excludes_disabled_member_or_user(
    make_tenant, make_membership, make_user, db_engine
):
    tenant = make_tenant()
    disabled_user = make_user(disabled=True)
    disabled_member = make_membership(
        tenant_id=tenant["id"], user_id=disabled_user["id"], status="active"
    )
    inactive_member = make_membership(tenant_id=tenant["id"], status="disabled")
    now = _now()
    with db_engine.begin() as conn:
        _insert_session(
            conn,
            tenant_id=tenant["id"],
            user_id=disabled_member["user_id"],
            membership_id=disabled_member["id"],
            status="active",
            expires_at=now + timedelta(hours=1),
            last_seen_at=now,
        )
        _insert_session(
            conn,
            tenant_id=tenant["id"],
            user_id=inactive_member["user_id"],
            membership_id=inactive_member["id"],
            status="active",
            expires_at=now + timedelta(hours=1),
            last_seen_at=now,
        )
    assert online_members.list_online_members(tenant["id"], limit=10) == []


def _seed_m_login(
    client,
    db_engine,
    make_tenant,
    make_user,
    *,
    codes: tuple[str, ...] = ("members.read",),
    login_name: str = "onlineop",
) -> dict:
    tenant = make_tenant()
    user = make_user(
        password_hash=hash_password("correct-password-123"), mfa_secret_ref=None
    )
    member_id = str(uuid.uuid4())
    now = user["created_at"]
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,"
                " login_name,display_name,status,authz_version)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,"
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,'Operator','active',1)"
            ),
            {
                "tenant": tenant["id"],
                "member": member_id,
                "user": user["id"],
                "login_name": login_name,
                "now": now,
            },
        )
        if codes:
            role_id = str(uuid.uuid4())
            conn.execute(
                text(
                    "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                    " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:role,'-','')),:now,"
                    ":now,1,'online-reader',1)"
                ),
                {"tenant": tenant["id"], "role": role_id, "now": now},
            )
            conn.execute(
                text(
                    "INSERT INTO role_permissions"
                    " (tenant_id,id,created_at,updated_at,version,role_id,permission_code)"
                    " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(UUID(),'-','')),:now,"
                    ":now,1,UNHEX(REPLACE(:role,'-','')),:code)"
                ),
                [
                    {"tenant": tenant["id"], "role": role_id, "now": now, "code": code}
                    for code in codes
                ],
            )
            conn.execute(
                text(
                    "INSERT INTO member_roles"
                    " (tenant_id,id,created_at,updated_at,version,membership_id,role_id)"
                    " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(UUID(),'-','')),:now,"
                    ":now,1,UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:role,'-','')))"
                ),
                {"tenant": tenant["id"], "member": member_id, "role": role_id, "now": now},
            )
    resp = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": login_name,
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )
    assert resp.status_code == 200, resp.text
    return {"tenant": tenant, "member_id": member_id}


def test_online_members_route_envelope_permission_and_no_store(
    client, db_engine, make_tenant, make_user
):
    seeded = _seed_m_login(client, db_engine, make_tenant, make_user)
    response = client.get("/api/v1/online-members")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()
    assert body["trace_id"]
    assert isinstance(body["data"], list)
    assert len(body["data"]) == 1
    row = body["data"][0]
    assert set(row) == {"id", "display_name", "last_seen_at", "session_count"}
    assert row["id"] == seeded["member_id"]


def test_online_members_route_requires_permission_and_session(
    client, db_engine, make_tenant, make_user
):
    _seed_m_login(
        client, db_engine, make_tenant, make_user, codes=(), login_name="noperm"
    )
    denied = client.get("/api/v1/online-members")
    assert denied.status_code == 403

    client.cookies.clear()
    unauthenticated = client.get("/api/v1/online-members")
    assert unauthenticated.status_code == 401
