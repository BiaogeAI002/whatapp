"""F07.03 independent translation worker（mock provider only）。"""

import argparse
import time

from sqlalchemy import select

from app import db
from app.modules.identity.models import JobRun
from app.modules.translations.service import process_translation


def claim_next_translation() -> tuple[str, str] | None:
    """领取一条最早的 pending 翻译任务（跨租户调度，行锁跳过）。"""

    with db.session() as session:
        run = session.execute(
            select(JobRun)
            .where(JobRun.kind == "translation", JobRun.status == "pending")
            .order_by(JobRun.created_at, JobRun.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        ).scalar_one_or_none()
        if run is None:
            return None
        return run.tenant_id, run.id


def run_once() -> bool:
    claimed = claim_next_translation()
    if claimed is None:
        return False
    tenant_id, job_id = claimed
    return process_translation(tenant_id, job_id)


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
