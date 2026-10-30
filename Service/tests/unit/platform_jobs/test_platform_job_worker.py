"""F21.02-H1C-A standalone Platform Job worker orchestration."""

from app.core.config import Settings
from app.workers import platform_job_worker as worker


def test_worker_builds_configured_dns_resolver(monkeypatch):
    seen: dict[str, object] = {}

    class Resolver:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(worker, "SystemDnsTxtResolver", Resolver)
    monkeypatch.setattr(
        worker,
        "process_next_domain_verification",
        lambda **kwargs: kwargs["resolver"].__class__ is Resolver,
    )
    settings = Settings(
        app_env="test",
        domain_verification_dns_nameservers="127.0.0.1, 127.0.0.2",
        domain_verification_dns_port=5353,
        domain_verification_dns_timeout_seconds=2.5,
    )

    assert worker.run_once(settings=settings)
    assert seen == {
        "nameservers": ("127.0.0.1", "127.0.0.2"),
        "port": 5353,
        "timeout_seconds": 2.5,
    }


def test_worker_uses_injected_resolver(monkeypatch):
    resolver = object()
    monkeypatch.setattr(
        worker,
        "process_next_domain_verification",
        lambda **kwargs: kwargs["resolver"] is resolver,
    )

    assert worker.run_once(
        settings=Settings(app_env="test"),
        resolver=resolver,
    )
