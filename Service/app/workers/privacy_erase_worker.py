"""Independent worker for approved Contact privacy erase Jobs."""

import argparse
import time

from app.core.config import Settings
from app.modules.privacy.erase_worker_service import (
    _claim_next_privacy_erase_job,
    process_privacy_erase_job,
)


def run_once(*, settings: Settings | None = None) -> bool:
    claim = _claim_next_privacy_erase_job()
    if claim is None:
        return False
    return process_privacy_erase_job(
        *claim,
        settings=settings or Settings(),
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
