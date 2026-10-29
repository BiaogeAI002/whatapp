"""F21.02-E stale outbound message reconciliation worker."""

import argparse
import time

from app.core.config import Settings
from app.modules.conversations.message_reconciliation import (
    recover_stale_submitting_messages,
)


def run_once(
    *,
    settings: Settings | None = None,
    older_than_seconds: int | None = None,
) -> bool:
    """Recover one bounded batch of messages whose provider lease was lost."""

    resolved = settings or Settings()
    result = recover_stale_submitting_messages(
        older_than_seconds=(
            older_than_seconds
            if older_than_seconds is not None
            else resolved.message_recovery_delay_seconds
        )
    )
    return result["recovered"] > 0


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
