"""Independent F09 local keyword scan worker."""

import argparse
import time

from app.modules.keywords.service import (
    has_pending_keyword_scan,
    process_next_keyword_scan,
)


def run_once() -> bool:
    """Claim and process at most one bounded keyword scan."""

    if not has_pending_keyword_scan():
        return False
    return process_next_keyword_scan()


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
