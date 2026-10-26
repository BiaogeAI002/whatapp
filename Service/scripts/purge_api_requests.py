#!/usr/bin/env python3
"""Bounded DEC05 cleanup for raw API request telemetry."""

import argparse
import os
import sys

from sqlalchemy.exc import SQLAlchemyError

_SERVICE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SERVICE_ROOT not in sys.path:
    sys.path.insert(0, _SERVICE_ROOT)

from app.modules.developer.observability import (  # noqa: E402
    API_REQUEST_RETENTION_DAYS,
    purge_expired_api_requests,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="按 DEC05 保留期清理 API 请求原始观测")
    parser.add_argument("--retain-days", type=int, default=API_REQUEST_RETENTION_DAYS)
    parser.add_argument("--batch-size", type=int, default=1000)
    parser.add_argument("--max-batches", type=int, default=10)
    args = parser.parse_args()
    if args.max_batches < 1 or args.max_batches > 1000:
        parser.error("--max-batches must be between 1 and 1000")

    deleted = 0
    try:
        for _ in range(args.max_batches):
            count = purge_expired_api_requests(
                retain_days=args.retain_days, batch_size=args.batch_size
            )
            deleted += count
            if count < args.batch_size:
                break
    except (ValueError, RuntimeError, SQLAlchemyError) as exc:
        print(f"清理失败：{exc}", file=sys.stderr)
        return 2
    print(f"deleted={deleted} retain_days={args.retain_days}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
