"""Independent F10.01A contact import validation/apply worker."""

import argparse
import time

from app.core.config import Settings
from app.modules.contact_imports.service import (
    _claim_next_apply_job,
    _claim_next_validation_job,
    process_apply_job,
    process_validation_job,
)


def run_once(*, settings: Settings | None = None) -> bool:
    """Claim and process at most one contact import job."""

    validation = _claim_next_validation_job()
    if validation is not None:
        tenant_id, import_id, job_id, generation = validation
        return process_validation_job(
            tenant_id,
            import_id,
            job_id,
            generation,
        )
    apply = _claim_next_apply_job()
    if apply is not None:
        tenant_id, import_id, job_id, generation = apply
        return process_apply_job(
            tenant_id,
            import_id,
            job_id,
            generation,
            settings=settings,
        )
    return False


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
