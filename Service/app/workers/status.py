"""Worker status probe: one read-only JSON line and a 0/1/2 exit code."""

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.contracts.schemas import API_VERSION

# 超过一个租约周期仍积压，视为降级；worker 的租约是 60s。
DEGRADED_PENDING_SECONDS = 60


def _counts(job_kind: str) -> tuple[int, int | None, int]:
    """Read-only job backlog for one worker kind."""
    with db.session() as session:
        row = session.execute(
            text(
                "SELECT "
                "COALESCE(SUM(status IN ('pending','retrying')), 0) AS pending, "
                "MAX(CASE WHEN status IN ('pending','retrying') THEN "
                "TIMESTAMPDIFF(SECOND, created_at, UTC_TIMESTAMP(6)) END) "
                "AS oldest_pending_seconds, "
                "COALESCE(SUM(status = 'running' "
                "AND lease_until IS NOT NULL "
                "AND lease_until <= UTC_TIMESTAMP(6)), 0) AS expired_leases "
                "FROM job_runs WHERE kind = :kind"
            ),
            {"kind": job_kind},
        ).mappings().one()
    oldest = row["oldest_pending_seconds"]
    return (
        int(row["pending"]),
        int(oldest) if oldest is not None else None,
        int(row["expired_leases"]),
    )


def collect_status(worker: str, job_kind: str) -> dict[str, Any]:
    try:
        pending, oldest, expired = _counts(job_kind)
    except (SQLAlchemyError, RuntimeError):
        return {
            "worker": worker,
            "db_ok": False,
            "pending": None,
            "oldest_pending_seconds": None,
            "expired_leases": None,
            "version": API_VERSION,
        }
    return {
        "worker": worker,
        "db_ok": True,
        "pending": pending,
        "oldest_pending_seconds": oldest,
        "expired_leases": expired,
        "version": API_VERSION,
    }


def status_exit_code(status: dict[str, Any]) -> int:
    if not status["db_ok"]:
        return 2
    if status["expired_leases"] > 0:
        return 1
    oldest = status["oldest_pending_seconds"]
    if oldest is not None and oldest > DEGRADED_PENDING_SECONDS:
        return 1
    return 0


def run_status(worker: str, job_kind: str) -> int:
    status = collect_status(worker, job_kind)
    print(json.dumps(status, ensure_ascii=False, separators=(",", ":")))
    return status_exit_code(status)
