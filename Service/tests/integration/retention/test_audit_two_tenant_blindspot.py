"""DEC05 审计清理：只删过期行，另一租户的未过期行必须原样保留。"""

import json
import uuid
from datetime import datetime, timedelta

from sqlalchemy import text


def _rid() -> str:
    return str(uuid.uuid4())


def _count(db_engine, tenant_id: str) -> int:
    with db_engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT COUNT(*) FROM audit_logs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant_id},
        ).scalar_one()


def test_audit_cleanup_keeps_other_tenant_rows(
    db_engine,
    make_tenant,
    make_membership,
):
    from app.modules.retention.audit import purge_audit_retention

    now = datetime(2026, 11, 27, 12, 0, 0)
    expired_at = now - timedelta(days=366)
    fresh_at = now - timedelta(days=1)
    expired_tenant = make_tenant()
    keep_tenant = make_tenant()
    expired_member = make_membership(
        tenant_id=expired_tenant["id"], status="active"
    )
    keep_member = make_membership(tenant_id=keep_tenant["id"], status="active")

    with db_engine.begin() as connection:
        for tenant, member, row_id, created_at, trace in (
            (
                expired_tenant,
                expired_member,
                _rid(),
                expired_at,
                "expired-row",
            ),
            (expired_tenant, expired_member, _rid(), fresh_at, "expired-tenant-fresh"),
            (keep_tenant, keep_member, _rid(), fresh_at, "fresh-row-1"),
            (keep_tenant, keep_member, _rid(), fresh_at, "fresh-row-2"),
        ):
            connection.execute(
                text(
                    "INSERT INTO audit_logs "
                    "(tenant_id,actor_id,actor_type,action,resource_type,"
                    "resource_id,result,trace_id,redacted_diff,id,created_at) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:actor,'-','')),'member','retention.blind',"
                    "'tenant',NULL,'success',:trace,:diff,"
                    "UNHEX(REPLACE(:id,'-','')),:created)"
                ),
                {
                    "tenant": tenant["id"],
                    "actor": member["id"],
                    "trace": trace,
                    "diff": json.dumps({"trace": trace}),
                    "id": row_id,
                    "created": created_at,
                },
            )
        for index in range(2):
            connection.execute(
                text(
                    "INSERT INTO platform_audit_logs "
                    "(actor_id,actor_type,action,target_tenant_id,resource_type,"
                    "resource_id,result,trace_id,redacted_metadata,id,created_at) "
                    "VALUES (NULL,'system','retention.blind',"
                    "UNHEX(REPLACE(:tenant,'-','')),'tenant',NULL,'success',"
                    ":trace,:metadata,UNHEX(REPLACE(:id,'-','')),:created)"
                ),
                {
                    "tenant": expired_tenant["id"],
                    "trace": f"platform-fresh-{index}",
                    "metadata": json.dumps({"index": index}),
                    "id": _rid(),
                    "created": fresh_at,
                },
            )

    assert _count(db_engine, expired_tenant["id"]) == 2
    assert _count(db_engine, keep_tenant["id"]) == 2

    # batch_size=1：一次只删一条，必须收敛且不误伤同租户未过期行/他租户。
    first = purge_audit_retention(retain_days=365, batch_size=1, now=now)
    assert first["audit_logs"] == 1
    assert _count(db_engine, expired_tenant["id"]) == 1
    assert _count(db_engine, keep_tenant["id"]) == 2

    second = purge_audit_retention(retain_days=365, batch_size=1, now=now)
    assert second["audit_logs"] == 0
    assert _count(db_engine, expired_tenant["id"]) == 1
    assert _count(db_engine, keep_tenant["id"]) == 2
    with db_engine.connect() as connection:
        platform_count = connection.execute(
            text("SELECT COUNT(*) FROM platform_audit_logs")
        ).scalar_one()
    assert platform_count == 2
