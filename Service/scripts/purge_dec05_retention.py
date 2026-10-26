#!/usr/bin/env python3
"""Bounded DEC05 cleanup for identity, support, audit, and keyword data."""

import argparse
import json
import os
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

_SERVICE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SERVICE_ROOT not in sys.path:
    sys.path.insert(0, _SERVICE_ROOT)

from app.modules.retention.audit import purge_audit_retention  # noqa: E402
from app.modules.retention.core import MAX_BATCH_SIZE  # noqa: E402
from app.modules.retention.identity import purge_identity_retention  # noqa: E402
from app.modules.retention.keywords import purge_keyword_retention  # noqa: E402
from app.modules.retention.support import purge_support_retention  # noqa: E402

DOMAIN_DEFAULTS = {
    "identity": 30,
    "support": 90,
    "audit": 365,
    "keywords": 90,
}
DOMAIN_ORDER = tuple(DOMAIN_DEFAULTS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="按 DEC05 保留期清理身份、支持、审计和关键词终态数据"
    )
    parser.add_argument(
        "--domain",
        choices=(*DOMAIN_ORDER, "all"),
        default="all",
    )
    parser.add_argument("--batch-size", type=int, default=1000)
    parser.add_argument("--max-batches", type=int, default=10)
    parser.add_argument("--retain-days", type=int)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if not 1 <= args.batch_size <= MAX_BATCH_SIZE:
        print(
            f"--batch-size must be between 1 and {MAX_BATCH_SIZE}",
            file=sys.stderr,
        )
        return 2
    if not 1 <= args.max_batches <= 1000:
        print("--max-batches must be between 1 and 1000", file=sys.stderr)
        return 2
    if args.retain_days is not None and args.retain_days < 1:
        print("--retain-days must be positive", file=sys.stderr)
        return 2

    selected = DOMAIN_ORDER if args.domain == "all" else (args.domain,)
    retain_by_domain = {
        domain: args.retain_days or DOMAIN_DEFAULTS[domain] for domain in selected
    }
    current = datetime.now(UTC).replace(tzinfo=None)
    cutoff_by_domain = {
        domain: (
            current - timedelta(days=days)
        ).isoformat(timespec="microseconds")
        for domain, days in retain_by_domain.items()
    }

    batches: dict[str, int] = {}
    deleted: dict[str, int] = {}
    try:
        for domain in selected:
            domain_batches, domain_deleted = _run_domain(
                domain,
                retain_days=retain_by_domain[domain],
                batch_size=args.batch_size,
                max_batches=args.max_batches,
                now=current,
                dry_run=args.dry_run,
            )
            batches[domain] = domain_batches
            for name, count in domain_deleted.items():
                deleted[name] = deleted.get(name, 0) + count
    except (RuntimeError, ValueError, SQLAlchemyError) as exc:
        print(f"清理失败：{exc}", file=sys.stderr)
        return 2

    print(
        json.dumps(
            {
                "domain": args.domain,
                "dry_run": args.dry_run,
                "retain_days_by_domain": retain_by_domain,
                "cutoff": cutoff_by_domain,
                "batches": batches,
                "deleted": deleted,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


def _run_domain(
    domain: str,
    *,
    retain_days: int,
    batch_size: int,
    max_batches: int,
    now: datetime,
    dry_run: bool,
) -> tuple[int, dict[str, int]]:
    function: Callable[..., dict[str, int]]
    if domain == "identity":
        function = purge_identity_retention
    elif domain == "support":
        function = purge_support_retention
    elif domain == "audit":
        function = purge_audit_retention
    elif domain == "keywords":
        function = purge_keyword_retention
    else:
        raise ValueError(f"unknown domain: {domain}")

    batches = 0
    totals: dict[str, int] = {}
    for _ in range(1 if dry_run else max_batches):
        batches += 1
        kwargs: dict[str, Any] = {
            "batch_size": batch_size,
            "now": now,
            "dry_run": dry_run,
        }
        if domain == "keywords":
            kwargs["hit_retain_days"] = retain_days
            kwargs["version_retain_days"] = 365
        else:
            kwargs["retain_days"] = retain_days
        result = function(**kwargs)
        for name, count in result.items():
            totals[name] = totals.get(name, 0) + count
        if dry_run or not any(result.values()):
            break
    return batches, totals


if __name__ == "__main__":
    raise SystemExit(main())
