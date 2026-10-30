"""Independent email notification delivery worker."""

import argparse
import time

from app.core.config import Settings
from app.modules.notifications.worker_service import run_once


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--batch-size", type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 1000:
        parser.error("--batch-size must be between 1 and 1000")
    settings = Settings()
    while True:
        processed = run_once(limit=args.batch_size, settings=settings)
        if args.once:
            return
        if not processed:
            time.sleep(max(args.interval, 0.2))


if __name__ == "__main__":
    main()
