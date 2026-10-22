"""Minimal connection-job worker for DEC04 check/revoke operations."""

import argparse
import time
from typing import cast

from sqlalchemy import select

from app import db
from app.core.config import Settings
from app.integrations.providers.base import ProviderAdapter
from app.integrations.providers.registry import build_provider_adapter
from app.modules.connections.service import process_next_connection_job
from app.modules.identity.models import JobRun


def run_once(
    *,
    settings: Settings | None = None,
    adapter: ProviderAdapter | None = None,
) -> bool:
    """Process at most one pending check/revoke job."""

    with db.session() as session:
        connection_id = session.execute(
            select(JobRun.resource_id)
            .where(
                JobRun.resource_type == "connection",
                JobRun.status.in_(("pending", "retrying")),
                JobRun.kind.in_(("connection_check", "connection_revoke")),
            )
            .order_by(JobRun.created_at, JobRun.id)
            .limit(1)
        ).scalar_one_or_none()
    if connection_id is None:
        return False
    resolved_settings = settings or cast(Settings, Settings())
    active_adapter = adapter or build_provider_adapter(resolved_settings)
    try:
        return process_next_connection_job(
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
