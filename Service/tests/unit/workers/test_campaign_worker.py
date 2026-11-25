"""D3 campaign worker entrypoint and shared status probe (no live DB)."""

import json
import logging
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError

from app.core.logging import JsonFormatter
from app.workers import campaign_worker as worker
from app.workers import status

_LOCK = object()


def _status_payload(capsys):
    output = capsys.readouterr().out
    assert output.endswith("\n")
    assert output.count("\n") == 1
    return json.loads(output)


def _patch_status(monkeypatch, counts):
    monkeypatch.setattr(status, "_counts", lambda job_kind: counts)


def test_status_healthy_exits_zero(monkeypatch, capsys):
    _patch_status(monkeypatch, (0, None, 0))
    assert status.run_status("campaign_worker", "campaign_validate") == 0
    payload = _status_payload(capsys)
    assert payload == {
        "worker": "campaign_worker",
        "db_ok": True,
        "pending": 0,
        "oldest_pending_seconds": None,
        "expired_leases": 0,
        "version": "0.3.0",
    }


@pytest.mark.parametrize(
    "counts",
    [(3, 61, 0), (0, None, 1)],
    ids=["stale-backlog", "expired-lease"],
)
def test_status_degraded_exits_one(monkeypatch, capsys, counts):
    _patch_status(monkeypatch, counts)
    assert status.run_status("campaign_worker", "campaign_validate") == 1
    assert _status_payload(capsys)["db_ok"] is True


def test_status_db_unreachable_exits_two(monkeypatch, capsys):
    def down(job_kind: str):
        raise OperationalError("SELECT 1", {}, RuntimeError("db down"))

    monkeypatch.setattr(status, "_counts", down)
    assert status.run_status("campaign_worker", "campaign_validate") == 2
    payload = _status_payload(capsys)
    assert payload["db_ok"] is False
    assert payload["pending"] is None
    assert payload["oldest_pending_seconds"] is None
    assert payload["expired_leases"] is None
    assert payload["version"] == "0.3.0"


def _patch_worker(monkeypatch, run_one, *, lock=_LOCK):
    settings = SimpleNamespace(log_output="stdout")
    monkeypatch.setattr(worker, "_settings", lambda: settings)
    monkeypatch.setattr(worker, "configure_logging", lambda value: None)
    monkeypatch.setattr(worker, "_acquire_singleton", lambda: lock)
    monkeypatch.setattr(worker, "_release_singleton", lambda value: None)
    monkeypatch.setattr(worker, "run_one", run_one)
    return settings


def test_main_once_runs_exactly_one_cycle(monkeypatch):
    calls = []

    def run_one():
        calls.append(True)
        return True

    _patch_worker(monkeypatch, run_one)
    assert worker.main(["--once"]) == 0
    assert calls == [True]


def test_main_status_does_not_start_worker(monkeypatch):
    monkeypatch.setattr(worker, "run_status", lambda name, kind: 2)
    monkeypatch.setattr(
        worker, "configure_logging", lambda value: pytest.fail("status must not log")
    )
    assert worker.main(["--status"]) == 2


def test_main_refuses_second_instance(monkeypatch, caplog):
    run_one_called = []
    _patch_worker(monkeypatch, lambda: run_one_called.append(True) or True, lock=None)

    with caplog.at_level(logging.ERROR, logger=worker.logger.name):
        assert worker.main(["--once"]) == 1

    assert run_one_called == []
    assert any(
        getattr(record, "event", None) == "worker_singleton_blocked"
        for record in caplog.records
    )


def test_main_exits_after_five_consecutive_failures(monkeypatch, caplog):
    calls = {"count": 0}

    def fail():
        calls["count"] += 1
        raise RuntimeError("worker failure")

    _patch_worker(monkeypatch, fail)
    monkeypatch.setattr(worker.time, "sleep", lambda seconds: None)

    with caplog.at_level(logging.ERROR, logger=worker.logger.name):
        assert worker.main(["--interval", "0"]) == 1

    assert calls["count"] == worker.MAX_CONSECUTIVE_FAILURES
    exiting = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "worker_exiting"
    ]
    assert len(exiting) == 1
    assert exiting[0].consecutive_failures == worker.MAX_CONSECUTIVE_FAILURES


def test_main_once_failure_returns_one_without_retry(monkeypatch, caplog):
    calls = {"count": 0}

    def fail():
        calls["count"] += 1
        raise RuntimeError("worker failure")

    _patch_worker(monkeypatch, fail)

    with caplog.at_level(logging.ERROR, logger=worker.logger.name):
        assert worker.main(["--once"]) == 1

    assert calls["count"] == 1


def test_worker_forces_stdout_logging(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        worker,
        "configure_logging",
        lambda settings: captured.update(log_output=settings.log_output),
    )
    monkeypatch.setattr(worker, "_acquire_singleton", lambda: object())
    monkeypatch.setattr(worker, "_release_singleton", lambda value: None)
    monkeypatch.setattr(worker, "run_one", lambda: True)

    assert worker.main(["--once"]) == 0
    assert captured == {"log_output": "stdout"}


def test_worker_started_event_is_rendered_by_json_formatter():
    record = logging.LogRecord(
        worker.logger.name, logging.INFO, __file__, 1, "ignored", (), None
    )
    record.event = "worker_started"
    record.worker = "campaign_worker"
    record.interval_seconds = 2.0
    payload = json.loads(JsonFormatter().format(record))
    assert payload["event"] == "worker_started"
    assert payload["msg"] == "Worker started"
    assert payload["worker"] == "campaign_worker"
    assert payload["interval_seconds"] == 2.0


def test_half_lease_event_is_rendered_by_json_formatter():
    record = logging.LogRecord(
        "app.modules.campaigns.validation",
        logging.WARNING,
        __file__,
        1,
        "ignored",
        (),
        None,
    )
    record.event = "campaign_validation_slow"
    record.job_id = "job-1"
    record.campaign_id = "campaign-1"
    record.elapsed_seconds = 31.0
    payload = json.loads(JsonFormatter().format(record))
    assert payload["event"] == "campaign_validation_slow"
    assert payload["msg"] == "Campaign validation exceeded half lease"
    assert payload["job_id"] == "job-1"
    assert payload["elapsed_seconds"] == 31.0
