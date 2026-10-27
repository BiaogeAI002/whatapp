"""Independent F20.01-A private file malware scan worker."""

import argparse
import time

from app.core.config import Settings
from app.modules.files.scanner import ClamAVScanner, MalwareScanner
from app.modules.files.service import (
    _claim_next_file_scan_job,
    has_pending_file_scan,
    process_file_scan_job,
)


def run_once(
    *,
    settings: Settings | None = None,
    scanner: MalwareScanner | None = None,
) -> bool:
    """Claim and process one file scan job, defaulting to fail-closed ClamAV."""

    if not has_pending_file_scan():
        return False
    resolved = settings or Settings()
    claim = _claim_next_file_scan_job()
    if claim is None:
        return False
    active_scanner = scanner or ClamAVScanner(
        host=resolved.clamav_host,
        port=resolved.clamav_port,
        timeout=resolved.clamav_timeout_seconds,
    )
    return process_file_scan_job(
        *claim,
        settings=resolved,
        scanner=active_scanner,
    )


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
