"""F21.02-H1C-A independent Platform Job worker."""

import argparse
import time

from app.core.config import Settings
from app.integrations.dns.client import DnsTxtResolver, SystemDnsTxtResolver
from app.modules.platform_jobs.domain_verification import (
    process_next_domain_verification,
)


def _build_resolver(settings: Settings) -> SystemDnsTxtResolver:
    nameservers = tuple(
        value.strip()
        for value in (settings.domain_verification_dns_nameservers or "").split(",")
        if value.strip()
    )
    return SystemDnsTxtResolver(
        nameservers=nameservers,
        port=settings.domain_verification_dns_port,
        timeout_seconds=settings.domain_verification_dns_timeout_seconds,
    )


def run_once(
    *,
    settings: Settings | None = None,
    resolver: DnsTxtResolver | None = None,
) -> bool:
    resolved = settings or Settings()
    return process_next_domain_verification(
        resolver=resolver or _build_resolver(resolved),
        settings=resolved,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args()
    while True:
        processed = run_once()
        if args.once:
            return
        if not processed:
            time.sleep(max(args.interval, 0.2))


if __name__ == "__main__":
    main()
