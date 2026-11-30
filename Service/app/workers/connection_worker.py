"""Minimal connection-job worker for DEC04 check/revoke operations."""

import argparse
import time
from datetime import UTC, datetime
from typing import cast

from sqlalchemy import and_, or_, select

from app import db
from app.core.config import Settings
from app.integrations.providers.base import ProviderAdapter
from app.integrations.providers.registry import build_provider_adapter
from app.modules.connections.service import (
    API_TEST_READ_CONNECTION_KIND,
    REMOTE_DELETE_KIND,
    process_next_connection_job,
)
from app.modules.identity.models import JobRun


def run_once(
    *,
    settings: Settings | None = None,
    adapter: ProviderAdapter | None = None,
) -> bool:
    """Process one due check/revoke Job, including an expired running lease."""

    current = datetime.now(UTC).replace(tzinfo=None)
    with db.session() as session:
        job_target = session.execute(
            select(JobRun.tenant_id, JobRun.resource_id)
            .where(
                JobRun.resource_type == "connection",
                JobRun.kind.in_(
                    (
                        "connection_check",
                        "connection_revoke",
                        API_TEST_READ_CONNECTION_KIND,
                        REMOTE_DELETE_KIND,
                    )
                ),
                or_(
                    JobRun.status == "pending",
                    and_(
                        JobRun.status == "retrying",
                        or_(
                            JobRun.next_retry_at.is_(None),
                            JobRun.next_retry_at <= current,
                        ),
                    ),
                    and_(
                        JobRun.status == "running",
                        JobRun.lease_until.is_not(None),
                        JobRun.lease_until <= current,
                    ),
                ),
            )
            .order_by(JobRun.created_at, JobRun.id)
            .limit(1)
        ).one_or_none()
    if job_target is None:
        return False
    tenant_id, connection_id = job_target
    resolved_settings = settings or cast(Settings, Settings())
    active_adapter = adapter or build_provider_adapter(resolved_settings)
    try:
        return process_next_connection_job(
            str(tenant_id),
            str(connection_id),
            settings=resolved_settings,
            adapter=active_adapter,
        )
    finally:
        close = getattr(active_adapter, "close", None)
        if close is not None and adapter is None:
            close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=2.0)
    args = parser.parse_args()
    while True:
        processed = run_once()
        if args.once:
            return
        if not processed:
            time.sleep(max(args.interval, 0.2))


if __name__ == "__main__":
    main()
