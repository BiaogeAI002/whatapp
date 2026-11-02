"""Independent F20.02-A private File deletion worker."""

import argparse
import time

from app.core.config import Settings
from app.modules.files.service import (
    _claim_next_file_delete_job,
    process_file_delete_job,
)


def run_once(*, settings: Settings | None = None) -> bool:
    claim = _claim_next_file_delete_job()
    if claim is None:
        return False
    return process_file_delete_job(
        *claim,
        settings=settings or Settings(),
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=1.0)
    args = parser.parse_args()
    while True:
        processed = run_once()
        if args.once:
            return
        if not processed:
            time.sleep(max(args.interval, 0.2))


if __name__ == "__main__":
    main()
