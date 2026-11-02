"""DEC05 identity terminal-record cleanup."""

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import text


def _rid() -> str:
    return str(uuid.uuid4())


def _exists(
    db_engine,
    table: str,
    row_id: str,
    *,
    tenant_scoped: bool,
    tenant_id: str | None = None,
) -> bool:
    where = "id=UNHEX(REPLACE(:id,'-',''))"
    if tenant_scoped:
        where = "tenant_id=UNHEX(REPLACE(:tenant,'-','')) AND " + where
    params = {"id": row_id, "tenant": tenant_id}
    with db_engine.connect() as connection:
        count = connection.execute(
            text(f"SELECT COUNT(*) FROM {table} WHERE {where}"),
            params,
        ).scalar_one()
    return bool(count)


def test_identity_cleanup_uses_terminal_time_and_preserves_dependencies(
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    make_platform_membership,
    make_support_grant,
):
    from app.modules.retention.identity import purge_identity_retention

    now = datetime(2026, 10, 25, 12, 0, 0)
    cutoff = now - timedelta(days=30)
    before_cutoff = cutoff - timedelta(microseconds=1)
    tenant = make_tenant()
    user = make_user()
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        status="active",
    )
    platform_member = make_platform_membership()

    auth_ids = {
        "active_future": _rid(),
        "expired_old": _rid(),
        "expired_cutoff": _rid(),
        "revoked_old": _rid(),
        "revoked_cutoff": _rid(),
    }
    platform_ids = {
        "active_future": _rid(),
        "expired_old": _rid(),
        "revoked_old": _rid(),
        "referenced_old": _rid(),
    }
    challenge_ids = {
        "consumed_old": _rid(),
        "consumed_cutoff": _rid(),
        "pending_old": _rid(),
        "pending_future": _rid(),
        "locked_old": _rid(),
        "expired_old": _rid(),
    }
    with db_engine.begin() as connection:
        for name, row_id in auth_ids.items():
            status = "active" if name == "active_future" else name.split("_")[0]
            expires_at = (
                now + timedelta(days=1)
                if name == "active_future"
                else cutoff if name == "expired_cutoff" else before_cutoff
            )
            if name == "revoked_old":
                expires_at = now + timedelta(hours=1)
            connection.execute(
                text(
                    "INSERT INTO auth_sessions "
                    "(tenant_id,id,created_at,updated_at,version,user_id,membership_id,"
                    "token_hash,status,expires_at,last_seen_at,authz_version,access_mode,"
                    "mfa_verified) VALUES "
                    "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                    ":created,:updated,1,UNHEX(REPLACE(:user,'-','')),"
                    "UNHEX(REPLACE(:member,'-','')),:token,:status,:expires,:last_seen,1,"
                    "'normal',0)"
                ),
                {
                    "tenant": tenant["id"],
                    "id": row_id,
                    "created": cutoff - timedelta(days=2),
                    "updated": cutoff if name == "revoked_cutoff" else before_cutoff,
                    "user": user["id"],
                    "member": member["id"],
                    "token": uuid.uuid4().hex,
                    "status": status,
                    "expires": expires_at,
                    "last_seen": before_cutoff,
                },
            )

        for name, row_id in platform_ids.items():
            status = "active" if name in {"active_future", "referenced_old"} else name.split("_")[0]
            expires_at = (
                now + timedelta(hours=1)
                if name in {"active_future", "revoked_old"}
                else before_cutoff
            )
            connection.execute(
                text(
                    "INSERT INTO platform_sessions "
                    "(id,created_at,updated_at,version,platform_membership_id,token_hash,"
                    "status,expires_at,last_seen_at,authz_version) VALUES "
                    "(UNHEX(REPLACE(:id,'-','')),:created,:updated,1,"
                    "UNHEX(REPLACE(:member,'-','')),:token,:status,:expires,:last_seen,1)"
                ),
                {
                    "id": row_id,
                    "created": cutoff - timedelta(days=2),
                    "updated": before_cutoff,
                    "member": platform_member["id"],
                    "token": uuid.uuid4().hex,
                    "status": status,
                    "expires": expires_at,
                    "last_seen": before_cutoff,
                },
            )

        for name, row_id in challenge_ids.items():
            status = name.split("_")[0]
            expires_at = (
                now + timedelta(hours=1)
                if name == "pending_future"
                else cutoff if name == "consumed_cutoff" else before_cutoff
            )
            consumed_at = cutoff if name == "consumed_cutoff" else before_cutoff
            if status != "consumed":
                consumed_at = None
            connection.execute(
                text(
                    "INSERT INTO auth_challenges "
                    "(id,created_at,updated_at,version,user_id,audience,tenant_id,subject_id,"
                    "challenge_hash,purpose,pending_secret_ref,status,attempts,expires_at,"
                    "consumed_at) VALUES "
                    "(UNHEX(REPLACE(:id,'-','')),:created,:updated,1,"
                    "UNHEX(REPLACE(:user,'-','')),'tenant',UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:member,'-','')),:hash,'login',NULL,:status,0,:expires,"
                    ":consumed)"
                ),
                {
                    "id": row_id,
                    "created": cutoff - timedelta(days=2),
                    "updated": cutoff if name == "consumed_cutoff" else before_cutoff,
                    "user": user["id"],
                    "tenant": tenant["id"],
                    "member": member["id"],
                    "hash": uuid.uuid4().hex,
                    "status": status,
                    "expires": expires_at,
                    "consumed": consumed_at,
                },
            )

        grant = make_support_grant(
            tenant_id=tenant["id"],
            support_user_id=platform_member["id"],
            approved_by=member["id"],
            expires_at=now + timedelta(hours=1),
        )
        connection.execute(
            text(
                "INSERT INTO support_sessions "
                "(tenant_id,id,created_at,updated_at,version,grant_id,platform_session_id,"
                "token_hash,status,expires_at) VALUES "
                "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                ":now,:now,1,UNHEX(REPLACE(:grant,'-','')),"
                "UNHEX(REPLACE(:platform,'-','')),:token,'revoked',:expires)"
            ),
            {
                "tenant": tenant["id"],
                "id": _rid(),
                "now": now,
                "grant": grant["id"],
                "platform": platform_ids["referenced_old"],
                "token": uuid.uuid4().hex,
                "expires": now + timedelta(hours=1),
            },
        )

    dry_run = purge_identity_retention(
        retain_days=30,
        batch_size=2,
        now=now,
        dry_run=True,
    )
    assert dry_run == {
        "auth_sessions": 2,
        "platform_sessions": 2,
        "auth_challenges": 2,
    }
    assert _exists(
        db_engine,
        "auth_sessions",
        auth_ids["expired_old"],
        tenant_scoped=True,
        tenant_id=tenant["id"],
    )

    first_deleted = purge_identity_retention(
        retain_days=30,
        batch_size=2,
        now=now,
    )
    assert first_deleted == dry_run
    assert not _exists(
        db_engine,
        "auth_sessions",
        auth_ids["expired_old"],
        tenant_scoped=True,
        tenant_id=tenant["id"],
    )
    assert _exists(
        db_engine,
        "auth_sessions",
        auth_ids["expired_cutoff"],
        tenant_scoped=True,
        tenant_id=tenant["id"],
    )
    assert _exists(
        db_engine,
        "auth_sessions",
        auth_ids["revoked_cutoff"],
        tenant_scoped=True,
        tenant_id=tenant["id"],
    )
    assert _exists(
        db_engine,
        "auth_sessions",
        auth_ids["active_future"],
        tenant_scoped=True,
        tenant_id=tenant["id"],
    )
    assert _exists(
        db_engine,
        "platform_sessions",
        platform_ids["referenced_old"],
        tenant_scoped=False,
    )

    deleted = first_deleted.copy()
    for _ in range(10):
        result = purge_identity_retention(
            retain_days=30,
            batch_size=2,
            now=now,
        )
        deleted = {key: deleted.get(key, 0) + value for key, value in result.items()}
        if not any(result.values()):
            break

    assert deleted == {
        "auth_sessions": 2,
        "platform_sessions": 2,
        "auth_challenges": 4,
    }
    assert _exists(
        db_engine,
        "platform_sessions",
        platform_ids["referenced_old"],
        tenant_scoped=False,
    )
    assert _exists(
        db_engine,
        "auth_challenges",
        challenge_ids["consumed_cutoff"],
        tenant_scoped=False,
    )
    assert _exists(
        db_engine,
        "auth_challenges",
        challenge_ids["pending_future"],
        tenant_scoped=False,
    )


@pytest.mark.parametrize(
    ("retain_days", "batch_size"),
    [(0, 1), (1, 0), (1, 10_001)],
)
def test_identity_cleanup_rejects_invalid_bounds(
    retain_days: int,
    batch_size: int,
):
    from app.modules.retention.identity import purge_identity_retention

    with pytest.raises(ValueError):
        purge_identity_retention(retain_days=retain_days, batch_size=batch_size)
