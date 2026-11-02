"""DEC05 support-access terminal-record cleanup."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import text


def _rid() -> str:
    return str(uuid.uuid4())


def _exists(
    db_engine,
    table: str,
    row_id: str,
    *,
    tenant_id: str | None = None,
) -> bool:
    where = "id=UNHEX(REPLACE(:id,'-',''))"
    if tenant_id is not None:
        where = "tenant_id=UNHEX(REPLACE(:tenant,'-','')) AND " + where
    with db_engine.connect() as connection:
        count = connection.execute(
            text(f"SELECT COUNT(*) FROM {table} WHERE {where}"),
            {"id": row_id, "tenant": tenant_id},
        ).scalar_one()
    return bool(count)


def test_support_cleanup_uses_terminal_time_and_fk_safe_order(
    db_engine,
    make_tenant,
    make_platform_membership,
    make_support_request,
    make_support_grant,
):
    from app.modules.retention.support import purge_support_retention

    now = datetime(2026, 10, 25, 12, 0, 0)
    cutoff = now - timedelta(days=90)
    before_cutoff = cutoff - timedelta(microseconds=1)
    tenant = make_tenant()
    platform_member = make_platform_membership()

    revoked_old = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=platform_member["id"],
        expires_at=now + timedelta(hours=1),
        revoked_at=before_cutoff,
        updated_at=before_cutoff,
    )
    expired_old = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=platform_member["id"],
        expires_at=before_cutoff,
        updated_at=before_cutoff,
    )
    cutoff_grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=platform_member["id"],
        expires_at=now + timedelta(hours=1),
        revoked_at=cutoff,
        updated_at=cutoff,
    )
    active_grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=platform_member["id"],
        expires_at=now + timedelta(hours=1),
    )

    approved_old = make_support_request(
        tenant_id=tenant["id"],
        support_user_id=platform_member["id"],
        decision="approved",
        grant_id=revoked_old["id"],
        decided_by=cutoff_grant["approved_by"],
        updated_at=before_cutoff,
    )
    make_support_request(
        tenant_id=tenant["id"],
        support_user_id=platform_member["id"],
        decision="rejected",
        decided_by=cutoff_grant["approved_by"],
        updated_at=before_cutoff,
    )
    pending_old = make_support_request(
        tenant_id=tenant["id"],
        support_user_id=platform_member["id"],
        decision="pending",
        updated_at=before_cutoff,
    )
    cutoff_request = make_support_request(
        tenant_id=tenant["id"],
        support_user_id=platform_member["id"],
        decision="approved",
        grant_id=cutoff_grant["id"],
        decided_by=cutoff_grant["approved_by"],
        updated_at=cutoff,
    )

    platform_ids = [_rid() for _ in range(4)]
    support_ids = {
        "revoked_old": _rid(),
        "expired_old": _rid(),
        "revoked_second": _rid(),
        "revoked_cutoff": _rid(),
        "active_future": _rid(),
    }
    with db_engine.begin() as connection:
        for platform_id in platform_ids:
            connection.execute(
                text(
                    "INSERT INTO platform_sessions "
                    "(id,created_at,updated_at,version,platform_membership_id,token_hash,"
                    "status,expires_at,last_seen_at,authz_version) VALUES "
                    "(UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    "UNHEX(REPLACE(:member,'-','')),:token,'active',:expires,:now,1)"
                ),
                {
                    "id": platform_id,
                    "now": now,
                    "member": platform_member["id"],
                    "token": uuid.uuid4().hex,
                    "expires": now + timedelta(days=1),
                },
            )

        session_rows = (
            ("revoked_old", revoked_old["id"], platform_ids[0], "revoked", now, before_cutoff),
            (
                "expired_old",
                expired_old["id"],
                platform_ids[1],
                "expired",
                before_cutoff,
                before_cutoff,
            ),
            ("revoked_second", revoked_old["id"], platform_ids[2], "revoked", now, before_cutoff),
            ("revoked_cutoff", cutoff_grant["id"], platform_ids[3], "revoked", now, cutoff),
            ("active_future", active_grant["id"], platform_ids[0], "active", now, now),
        )
        for name, grant_id, platform_id, status, expires_at, updated_at in session_rows:
            connection.execute(
                text(
                    "INSERT INTO support_sessions "
                    "(tenant_id,id,created_at,updated_at,version,grant_id,"
                    "platform_session_id,token_hash,status,expires_at) VALUES "
                    "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                    ":created,:updated,1,UNHEX(REPLACE(:grant,'-','')),"
                    "UNHEX(REPLACE(:platform,'-','')),:token,:status,:expires)"
                ),
                {
                    "tenant": tenant["id"],
                    "id": support_ids[name],
                    "created": before_cutoff,
                    "updated": updated_at,
                    "grant": grant_id,
                    "platform": platform_id,
                    "token": uuid.uuid4().hex,
                    "status": status,
                    "expires": expires_at,
                },
            )

    dry_run = purge_support_retention(
        retain_days=90,
        batch_size=2,
        now=now,
        dry_run=True,
    )
    assert dry_run == {
        "support_sessions": 2,
        "support_access_requests": 2,
        "support_access_grants": 1,
    }
    assert _exists(
        db_engine,
        "support_sessions",
        support_ids["revoked_old"],
        tenant_id=tenant["id"],
    )

    first_deleted = purge_support_retention(
        retain_days=90,
        batch_size=2,
        now=now,
    )
    assert first_deleted == dry_run
    assert not _exists(
        db_engine,
        "support_access_requests",
        approved_old["id"],
        tenant_id=tenant["id"],
    )
    assert _exists(
        db_engine,
        "support_access_requests",
        pending_old["id"],
        tenant_id=tenant["id"],
    )

    deleted = first_deleted.copy()
    for _ in range(10):
        result = purge_support_retention(
            retain_days=90,
            batch_size=2,
            now=now,
        )
        deleted = {key: deleted.get(key, 0) + value for key, value in result.items()}
        if not any(result.values()):
            break

    assert deleted == {
        "support_sessions": 3,
        "support_access_requests": 2,
        "support_access_grants": 2,
    }
    assert _exists(
        db_engine,
        "support_access_requests",
        pending_old["id"],
        tenant_id=tenant["id"],
    )
    assert _exists(
        db_engine,
        "support_access_requests",
        cutoff_request["id"],
        tenant_id=tenant["id"],
    )
    assert _exists(
        db_engine,
        "support_access_grants",
        cutoff_grant["id"],
        tenant_id=tenant["id"],
    )
    assert _exists(
        db_engine,
        "support_sessions",
        support_ids["revoked_cutoff"],
        tenant_id=tenant["id"],
    )
    assert _exists(
        db_engine,
        "support_sessions",
        support_ids["active_future"],
        tenant_id=tenant["id"],
    )
