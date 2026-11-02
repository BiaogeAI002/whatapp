"""Shared retention bounds and UTC helpers."""

from datetime import UTC, datetime

MAX_BATCH_SIZE = 10_000


def utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def validate_cleanup_args(*, retain_days: int, batch_size: int) -> None:
    if retain_days < 1:
        raise ValueError("retain_days must be positive")
    if not 1 <= batch_size <= MAX_BATCH_SIZE:
        raise ValueError(f"batch_size must be 1..{MAX_BATCH_SIZE}")


def add_bounded_rows(
    candidates: list[tuple[str, str]],
    rows,
    *,
    remaining: int,
) -> None:
    """Append composite tenant/id keys without exceeding one transaction bound."""
    for row in rows[:remaining]:
        key = (row.tenant_id, row.id)
        if key not in candidates:
            candidates.append(key)
