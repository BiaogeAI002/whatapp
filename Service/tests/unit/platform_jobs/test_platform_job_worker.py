"""F21.02-H1C-A standalone Platform Job worker orchestration."""

import sys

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


def test_worker_cli_once_runs_without_sleep(monkeypatch):
    calls: list[bool] = []
    monkeypatch.setattr(sys, "argv", ["platform-job-worker", "--once"])
    monkeypatch.setattr(worker, "run_once", lambda: calls.append(True) or True)

    worker.main()

    assert calls == [True]


def test_worker_cli_sleeps_when_no_job_is_ready(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["platform-job-worker", "--interval", "0.01"],
    )
    monkeypatch.setattr(worker, "run_once", lambda: False)

    def stop_loop(seconds: float) -> None:
        assert seconds == 0.2
        raise RuntimeError("stop")

    monkeypatch.setattr(worker.time, "sleep", stop_loop)
    try:
        worker.main()
    except RuntimeError as exc:
        assert str(exc) == "stop"
    else:
        raise AssertionError("worker loop did not sleep")
