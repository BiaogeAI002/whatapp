"""Independent F10.01A contact import validation/apply worker."""

import argparse
import time

from app.modules.contact_imports.service import (
    _claim_next_validation_job,
    process_validation_job,
)


def run_once() -> bool:
    """Claim and process at most one contact import job."""

    claim = _claim_next_validation_job()
    if claim is None:
        return False
    tenant_id, import_id, job_id, generation = claim
    return process_validation_job(
        tenant_id,
        import_id,
        job_id,
        generation,
    )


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
