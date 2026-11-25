"""F06.02B media worker CLI lifecycle without database or network."""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.workers import message_media_worker as worker


def test_run_once_uses_injected_collaborators_and_keeps_adapter_open(monkeypatch):
    calls: dict[str, object] = {}
    adapter = MagicMock()
    scanner = MagicMock()
    settings = SimpleNamespace()

    def fake_run_once(**kwargs):
        calls.update(kwargs)
        return True

    monkeypatch.setattr(worker, "media_run_once", fake_run_once)

    assert (
        worker.run_once(
            settings=settings,
            adapter=adapter,
            scanner=scanner,
        )
        is True
    )
    assert calls == {
        "settings": settings,
        "adapter": adapter,
        "scanner": scanner,
    }
    adapter.close.assert_not_called()


def test_run_once_builds_and_closes_owned_adapter_on_failure(monkeypatch):
    adapter = MagicMock()
    scanner = MagicMock()
    settings = SimpleNamespace(
        clamav_host="clamav",
        clamav_port=3310,
        clamav_timeout_seconds=5.0,
    )
    monkeypatch.setattr(worker, "Settings", lambda: settings)
    monkeypatch.setattr(worker, "build_provider_adapter", lambda _settings: adapter)
    monkeypatch.setattr(worker, "ClamAVScanner", lambda **_kwargs: scanner)

    def fail(**_kwargs):
        raise RuntimeError("worker failed")

    monkeypatch.setattr(worker, "media_run_once", fail)

    with pytest.raises(RuntimeError, match="worker failed"):
        worker.run_once()

    adapter.close.assert_called_once()


def test_main_once_runs_exactly_one_cycle(monkeypatch):
    calls = []
    monkeypatch.setattr(worker, "run_once", lambda: calls.append(True) or True)
    monkeypatch.setattr(sys, "argv", ["message_media_worker", "--once"])

    worker.main()

    assert calls == [True]


def test_main_idle_cycle_waits_at_least_point_two_seconds(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(worker, "run_once", lambda: False)
    monkeypatch.setattr(sys, "argv", ["message_media_worker", "--interval", "0"])

    def stop(seconds: float):
        sleeps.append(seconds)
        raise RuntimeError("stop")

    monkeypatch.setattr(worker.time, "sleep", stop)

    with pytest.raises(RuntimeError, match="stop"):
        worker.main()

    assert sleeps == [0.2]
