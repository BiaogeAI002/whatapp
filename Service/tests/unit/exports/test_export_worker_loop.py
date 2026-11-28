"""Export worker loop and command entrypoint behavior."""

import runpy
import sys

import pytest

from app.workers import export_worker


def test_main_once_returns_after_empty_poll(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["export_worker", "--once"])
    monkeypatch.setattr(export_worker, "run_once", lambda: False)

    export_worker.main()


def test_main_sleeps_after_empty_poll(monkeypatch):
    calls = 0
    sleeps: list[float] = []

    def run_once() -> bool:
        nonlocal calls
        calls += 1
        if calls == 1:
            return False
        raise KeyboardInterrupt

    monkeypatch.setattr(sys, "argv", ["export_worker", "--interval", "0"])
    monkeypatch.setattr(export_worker, "run_once", run_once)
    monkeypatch.setattr(export_worker.time, "sleep", sleeps.append)

    with pytest.raises(KeyboardInterrupt):
        export_worker.main()
    assert sleeps == [0.2]


def test_main_polls_again_immediately_after_processed_job(monkeypatch):
    events: list[str] = []

    def run_once() -> bool:
        events.append("poll")
        if len(events) == 1:
            return True
        raise KeyboardInterrupt

    monkeypatch.setattr(sys, "argv", ["export_worker"])
    monkeypatch.setattr(export_worker, "run_once", run_once)
    monkeypatch.setattr(
        export_worker.time, "sleep", lambda seconds: events.append(f"sleep({seconds})")
    )

    with pytest.raises(KeyboardInterrupt):
        export_worker.main()
    assert events == ["poll", "poll"]


def test_module_entrypoint_runs_once(monkeypatch):
    from app.modules.exports import service

    monkeypatch.setattr(sys, "argv", ["export_worker", "--once"])
    monkeypatch.setattr(service, "_claim_next_export_job", lambda: None)
    sys.modules.pop("app.workers.export_worker", None)

    runpy.run_module("app.workers.export_worker", run_name="__main__")
