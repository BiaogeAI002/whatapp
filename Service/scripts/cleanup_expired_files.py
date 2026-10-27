#!/usr/bin/env python3
"""Bounded F20.02-B1 cleanup for expired Export File bytes."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime

from sqlalchemy.exc import SQLAlchemyError

_SERVICE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SERVICE_ROOT not in sys.path:
    sys.path.insert(0, _SERVICE_ROOT)

from app.modules.files.retention import (  # noqa: E402
    enqueue_expired_export_files,
)
from app.modules.retention.core import MAX_BATCH_SIZE  # noqa: E402
from app.workers.file_delete_worker import (  # noqa: E402
    run_once as run_file_delete_once,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="有界清理已到期的私有 Export File 字节"
    )
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument("--max-runs", type=int, default=10)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--process-jobs", action="store_true")
    args = parser.parse_args(argv)

    if not 1 <= args.batch_size <= MAX_BATCH_SIZE:
        print(
            f"--batch-size must be between 1 and {MAX_BATCH_SIZE}",
            file=sys.stderr,
        )
        return 2
    if not 1 <= args.max_runs <= 1000:
        print("--max-runs must be between 1 and 1000", file=sys.stderr)
        return 2
    if args.dry_run and args.process_jobs:
        print("--dry-run cannot be combined with --process-jobs", file=sys.stderr)
        return 2

    current = datetime.now(UTC).replace(tzinfo=None)
    totals = {
        "candidates": 0,
        "enqueued": 0,
        "reused": 0,
        "skipped": 0,
        "processed": 0,
    }
    runs = 0
    try:
        for _ in range(args.max_runs):
            runs += 1
            result = enqueue_expired_export_files(
                batch_size=args.batch_size,
                now=current,
                dry_run=args.dry_run,
            )
            for key in ("candidates", "enqueued", "reused", "skipped"):
                totals[key] += result[key]

            if args.dry_run:
                break

            processed = False
            if args.process_jobs:
                processed = run_file_delete_once()
                totals["processed"] += int(processed)

            if not args.process_jobs and result["enqueued"] == 0:
                break
            if args.process_jobs and result["enqueued"] == 0 and not processed:
                break
    except (RuntimeError, ValueError, SQLAlchemyError) as exc:
        print(f"清理失败：{exc}", file=sys.stderr)
        return 2

    print(
        json.dumps(
            {
                "dry_run": args.dry_run,
                "process_jobs": args.process_jobs,
                "runs": runs,
                **totals,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
