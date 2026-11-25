"""F21.01-F online members: tenant-scoped recent active sessions grouped per member."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from support_fixtures import p_login

from app.modules.identity.security import hash_password, token_hash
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
    authz_version: int = 1,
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
            " :authz_version, 'normal', 0)"
        ),
        {
            "tenant": tenant_id,
            "user": user_id,
            "member": membership_id,
            "token": uuid.uuid4().hex + uuid.uuid4().hex,
            "status": status,
            "expires": expires_at,
            "last_seen": last_seen_at,
            "authz_version": authz_version,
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
    enabled_user = make_user()
    enabled_member = make_membership(
        tenant_id=tenant["id"], user_id=enabled_user["id"], status="active"
    )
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
            user_id=enabled_member["user_id"],
            membership_id=enabled_member["id"],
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
    rows = online_members.list_online_members(tenant["id"], limit=10)
    assert [row["id"] for row in rows] == [enabled_member["id"]]


def test_online_members_excludes_authz_version_mismatch(
    make_tenant, make_membership, db_engine
):
    tenant = make_tenant()
    member = make_membership(
        tenant_id=tenant["id"],
        status="active",
        display_name="Stale authorization",
        authz_version=2,
    )
    now = _now()
    with db_engine.begin() as conn:
        _insert_session(
            conn,
            tenant_id=tenant["id"],
            user_id=member["user_id"],
            membership_id=member["id"],
            status="active",
            expires_at=now + timedelta(hours=1),
            last_seen_at=now,
            authz_version=1,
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
    client, db_engine, make_tenant, make_user, record_property
):
    seeded = _seed_m_login(client, db_engine, make_tenant, make_user)
    request_id = str(uuid.uuid4())
    response = client.get("/api/v1/online-members", headers={"X-Request-ID": request_id})
    record_property("http", response.status_code)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()
    assert set(body) == {"data", "trace_id"}
    trace_matches = body["trace_id"] == response.headers["X-Request-ID"] == request_id
    record_property("trace_matches", trace_matches)
    assert trace_matches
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


def test_online_members_route_keeps_other_tenants_out_of_response(
    client, db_engine, make_tenant, make_user, make_membership
):
    seeded = _seed_m_login(client, db_engine, make_tenant, make_user)
    foreign = make_tenant()
    foreign_user = make_user()
    foreign_member = make_membership(
        tenant_id=foreign["id"], user_id=foreign_user["id"], status="active"
    )
    now = _now()
    with db_engine.begin() as conn:
        _insert_session(
            conn,
            tenant_id=foreign["id"],
            user_id=foreign_member["user_id"],
            membership_id=foreign_member["id"],
            status="active",
            expires_at=now + timedelta(hours=1),
            last_seen_at=now,
        )

    response = client.get("/api/v1/online-members")
    assert response.status_code == 200, response.text
    ids = [row["id"] for row in response.json()["data"]]
    assert seeded["member_id"] in ids
    assert foreign_member["id"] not in ids


def test_online_members_route_rejects_valid_support_session(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    csrf, _, member_id, _ = p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    grant = make_support_grant(
        support_user_id=member_id,
        allowed_actions=["members.read"],
        resource_scope="{}",
        expires_at=_now() + timedelta(hours=1),
    )
    created = client.post(
        f"/api/v1/tenants/{grant['tenant_id']}/support-sessions",
        json={"grant_id": grant["id"]},
        headers={"Origin": "http://testserver", "X-CSRF-Token": csrf},
    )
    assert created.status_code == 201, created.text
    token = client.cookies.get("wa_support_session")
    client.cookies.clear()
    client.cookies.set("wa_support_session", token)
    response = client.get("/api/v1/online-members")
    assert response.status_code == 401, response.text


def test_online_members_route_rejects_api_key_identity(
    client, db_engine, make_tenant, make_user
):
    seeded = _seed_m_login(client, db_engine, make_tenant, make_user)
    secret = "wak_onlinekey_" + uuid.uuid4().hex
    now = _now()
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO api_keys (tenant_id,id,created_at,updated_at,version,name,"
                " prefix,secret_hash,scopes,resource_scope,status,expires_at,created_by)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,"
                " 1,'online-key','onlinekey',:hash,:scopes,'{}','active',NULL,"
                " UNHEX(REPLACE(:member,'-','')))"
            ),
            {
                "tenant": seeded["tenant"]["id"],
                "id": str(uuid.uuid4()),
                "now": now,
                "hash": token_hash(secret),
                "scopes": '["members.read"]',
                "member": seeded["member_id"],
            },
        )
    client.cookies.clear()
    response = client.get(
        "/api/v1/online-members", headers={"X-API-Key": secret}
    )
    assert response.status_code == 401, response.text
