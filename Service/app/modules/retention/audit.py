"""Controlled DEC05 cleanup for tenant and platform audit retention."""

from datetime import datetime, timedelta

from sqlalchemy import delete, select, tuple_

from app import db
from app.modules.identity.models import AuditLog, PlatformAuditLog
from app.modules.retention.core import (
    utc_naive,
    utc_now_naive,
    validate_cleanup_args,
)


def purge_audit_retention(
    *,
    retain_days: int = 365,
    batch_size: int = 1000,
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Delete bounded audit batches strictly older than the DEC05 cutoff.

    This function is the maintenance-only exception to business append-only
    behavior. It never writes a cleanup audit row, so repeated runs converge and
    the cleanup cannot extend its own retention.
    """
    validate_cleanup_args(retain_days=retain_days, batch_size=batch_size)
    cutoff = utc_naive(now) if now is not None else utc_now_naive()
    cutoff -= timedelta(days=retain_days)

    with db.session() as session:
        tenant_keys = [
            (row.tenant_id, row.id)
            for row in session.execute(
                select(AuditLog.tenant_id, AuditLog.id)
                .where(AuditLog.created_at < cutoff)
                .order_by(AuditLog.created_at, AuditLog.id)
                .limit(batch_size)
            ).all()
        ]
        platform_ids = [
            row.id
            for row in session.execute(
                select(PlatformAuditLog.id)
                .where(PlatformAuditLog.created_at < cutoff)
                .order_by(PlatformAuditLog.created_at, PlatformAuditLog.id)
                .limit(batch_size)
            ).all()
        ]
        counts = {
            "audit_logs": len(tenant_keys),
            "platform_audit_logs": len(platform_ids),
        }
        if dry_run:
            return counts

        if tenant_keys:
            session.execute(
                delete(AuditLog).where(
                    tuple_(AuditLog.tenant_id, AuditLog.id).in_(tenant_keys)
                )
            )
        if platform_ids:
            session.execute(
                delete(PlatformAuditLog).where(
                    PlatformAuditLog.id.in_(platform_ids)
                )
            )
        session.commit()
        return counts
