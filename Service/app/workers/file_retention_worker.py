"""Independent F20.02-B1 expired Export File retention worker."""

import argparse
import time

from app.core.config import Settings
from app.modules.files.retention import enqueue_expired_export_files
from app.workers.file_delete_worker import run_once as run_file_delete_once


def run_once(
    *,
    settings: Settings | None = None,
    batch_size: int = 200,
) -> bool:
    result = enqueue_expired_export_files(batch_size=batch_size)
    processed = run_file_delete_once(settings=settings)
    return result["enqueued"] > 0 or processed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=60.0)
    parser.add_argument("--batch-size", type=int, default=200)
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 10_000:
        parser.error("--batch-size must be between 1 and 10000")
    while True:
        processed = run_once(batch_size=args.batch_size)
        if args.once:
            return
        if not processed:
            time.sleep(max(args.interval, 0.2))


if __name__ == "__main__":
    main()
