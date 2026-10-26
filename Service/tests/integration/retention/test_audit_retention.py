"""DEC05 controlled audit-log retention."""

import json
import uuid
from datetime import datetime, timedelta

from sqlalchemy import text


def _rid() -> str:
    return str(uuid.uuid4())


def _tenant_exists(db_engine, tenant_id: str, row_id: str) -> bool:
    with db_engine.connect() as connection:
        return bool(
            connection.execute(
                text(
                    "SELECT COUNT(*) FROM audit_logs "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"tenant": tenant_id, "id": row_id},
            ).scalar_one()
        )


def _platform_exists(db_engine, row_id: str) -> bool:
    with db_engine.connect() as connection:
        return bool(
            connection.execute(
                text(
                    "SELECT COUNT(*) FROM platform_audit_logs "
                    "WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": row_id},
            ).scalar_one()
        )


def test_audit_cleanup_is_bounded_and_keeps_cutoff(
    db_engine,
    make_tenant,
    make_membership,
):
    from app.modules.retention.audit import purge_audit_retention

    now = datetime(2026, 10, 25, 12, 0, 0)
    cutoff = now - timedelta(days=365)
    before_cutoff = cutoff - timedelta(microseconds=1)
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"], status="active")

    tenant_old = [_rid() for _ in range(3)]
    tenant_cutoff = _rid()
    tenant_new = _rid()
    platform_old = [_rid() for _ in range(3)]
    platform_cutoff = _rid()
    platform_new = _rid()

    with db_engine.begin() as connection:
        for index, row_id in enumerate((*tenant_old, tenant_cutoff, tenant_new)):
            created_at = (
                before_cutoff
                if row_id in tenant_old
                else cutoff if row_id == tenant_cutoff else now
            )
            connection.execute(
                text(
                    "INSERT INTO audit_logs "
                    "(tenant_id,actor_id,actor_type,action,resource_type,resource_id,result,"
                    "trace_id,redacted_diff,id,created_at) VALUES "
                    "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:actor,'-','')),"
                    "'member','retention.test','tenant',NULL,'success',:trace,:diff,"
                    "UNHEX(REPLACE(:id,'-','')),:created)"
                ),
                {
                    "tenant": tenant["id"],
                    "actor": member["id"],
                    "trace": f"tenant-{index}",
                    "diff": json.dumps({"index": index}),
                    "id": row_id,
                    "created": created_at,
                },
            )
        for index, row_id in enumerate((*platform_old, platform_cutoff, platform_new)):
            created_at = (
                before_cutoff
                if row_id in platform_old
                else cutoff if row_id == platform_cutoff else now
            )
            connection.execute(
                text(
                    "INSERT INTO platform_audit_logs "
                    "(actor_id,actor_type,action,target_tenant_id,resource_type,resource_id,"
                    "result,trace_id,redacted_metadata,id,created_at) VALUES "
                    "(NULL,'system','retention.test',UNHEX(REPLACE(:tenant,'-','')),"
                    "'tenant',NULL,'success',:trace,:metadata,"
                    "UNHEX(REPLACE(:id,'-','')),:created)"
                ),
                {
                    "tenant": tenant["id"],
                    "trace": f"platform-{index}",
                    "metadata": json.dumps({"index": index}),
                    "id": row_id,
                    "created": created_at,
                },
            )

    dry_run = purge_audit_retention(
        retain_days=365,
        batch_size=2,
        now=now,
        dry_run=True,
    )
    assert dry_run == {"audit_logs": 2, "platform_audit_logs": 2}
    assert _tenant_exists(db_engine, tenant["id"], tenant_old[0])

    first_deleted = purge_audit_retention(
        retain_days=365,
        batch_size=2,
        now=now,
    )
    assert first_deleted == dry_run

    deleted = first_deleted.copy()
    for _ in range(10):
        result = purge_audit_retention(
            retain_days=365,
            batch_size=2,
            now=now,
        )
        deleted = {key: deleted.get(key, 0) + value for key, value in result.items()}
        if not any(result.values()):
            break

    assert deleted == {"audit_logs": 3, "platform_audit_logs": 3}
    assert _tenant_exists(db_engine, tenant["id"], tenant_cutoff)
    assert _tenant_exists(db_engine, tenant["id"], tenant_new)
    assert _platform_exists(db_engine, platform_cutoff)
    assert _platform_exists(db_engine, platform_new)
