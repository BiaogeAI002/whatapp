"""Independent F06.02B inbound media worker."""

import argparse
import time

from app.core.config import Settings
from app.integrations.providers.registry import build_provider_adapter
from app.modules.conversations.media import run_once as media_run_once
from app.modules.files.scanner import ClamAVScanner


def run_once(
    *,
    settings: Settings | None = None,
    adapter=None,
    scanner=None,
) -> bool:
    resolved = settings or Settings()
    active_adapter = adapter or build_provider_adapter(resolved)
    active_scanner = scanner or ClamAVScanner(
        host=resolved.clamav_host,
        port=resolved.clamav_port,
        timeout=resolved.clamav_timeout_seconds,
    )
    try:
        return media_run_once(
            settings=resolved,
            adapter=active_adapter,
            scanner=active_scanner,
        )
    finally:
        close = getattr(active_adapter, "close", None)
        if close is not None and adapter is None:
            close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=2.0)
    args = parser.parse_args()
    while True:
        processed = run_once()
        if args.once:
            return
        if not processed:
            time.sleep(max(args.interval, 0.2))


if __name__ == "__main__":
    main()
