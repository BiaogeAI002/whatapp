"""Independent F06.02A outbound message worker."""

import argparse
import time
from typing import cast

from app.core.config import Settings
from app.integrations.providers.base import ProviderAdapter
from app.integrations.providers.registry import build_provider_adapter
from app.modules.conversations.outbound import (
    has_queued_outbound,
    process_next_outbound,
)


def run_once(
    *,
    settings: Settings | None = None,
    adapter: ProviderAdapter | None = None,
) -> bool:
    """Claim and process at most one queued outbound message."""

    if not has_queued_outbound():
        return False
    resolved_settings = settings or cast(Settings, Settings())
    active_adapter = adapter or build_provider_adapter(resolved_settings)
    try:
        return process_next_outbound(
            settings=resolved_settings,
            adapter=active_adapter,
        )
    finally:
        close = getattr(active_adapter, "close", None)
        if close is not None and adapter is None:
            close()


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
