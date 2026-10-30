"""F21.02-E stale outbound message reconciliation worker."""

import argparse
import time

from app.core.config import Settings
from app.integrations.providers.base import ProviderAdapter, ProviderError
from app.integrations.providers.registry import build_provider_adapter
from app.modules.conversations.message_reconciliation import (
    apply_provider_message_evidence,
    claim_provider_reconciliation_candidates,
    recover_stale_submitting_messages,
)


def run_once(
    *,
    settings: Settings | None = None,
    older_than_seconds: int | None = None,
    adapter: ProviderAdapter | None = None,
) -> bool:
    """先收敛丢失租约的消息，再用精确外部 ID 查询有界批次的 provider 回执。"""

    resolved = settings or Settings()
    recovered = recover_stale_submitting_messages(
        older_than_seconds=(
            older_than_seconds
            if older_than_seconds is not None
            else resolved.message_recovery_delay_seconds
        )
    )
    candidates = claim_provider_reconciliation_candidates(
        batch_size=resolved.message_provider_reconciliation_batch_size,
        retry_after_seconds=(
            resolved.message_provider_reconciliation_retry_seconds
        ),
    )
    if not candidates:
        return recovered["recovered"] > 0

    active_adapter: ProviderAdapter
    try:
        active_adapter = adapter or build_provider_adapter(resolved)
    except ProviderError:
        return True
    try:
        for candidate in candidates:
            try:
                evidence = active_adapter.fetch_message_evidence(
                    candidate.instance,
                    candidate.external_message_id,
                )
            except ProviderError:
                # 空结果和 provider 故障都只保留 unknown，由现有退避字段等待下轮。
                continue
            if evidence is None:
                continue
            apply_provider_message_evidence(
                candidate,
                evidence.statuses,
            )
        return True
    finally:
        close = getattr(active_adapter, "close", None)
        if close is not None and adapter is None:
            close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=10.0)
    parser.add_argument("--older-than-seconds", type=int)
    args = parser.parse_args()
    if args.older_than_seconds is not None and not 30 <= args.older_than_seconds <= 3600:
        parser.error("--older-than-seconds must be between 30 and 3600")
    while True:
        processed = run_once(older_than_seconds=args.older_than_seconds)
        if args.once:
            return
        if not processed:
            time.sleep(max(args.interval, 0.2))


if __name__ == "__main__":
    main()
