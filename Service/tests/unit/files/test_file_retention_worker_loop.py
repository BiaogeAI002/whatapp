"""F20.02-B1 retention worker loop and command entrypoint behavior."""

import sys
from unittest.mock import Mock

import pytest

from app.workers import file_retention_worker


def test_run_once_enqueues_then_drains_one_delete_job(monkeypatch):
    calls: list[str] = []
    expected_settings = object()

    def fake_enqueue(*, batch_size):
        assert batch_size == 25
        calls.append("enqueue")
        return {
            "candidates": 1,
            "enqueued": 1,
            "reused": 0,
            "skipped": 0,
        }

    def fake_delete(*, settings):
        assert settings is expected_settings
        calls.append("delete")
        return True

    monkeypatch.setattr(
        file_retention_worker,
        "enqueue_expired_export_files",
        fake_enqueue,
    )
    monkeypatch.setattr(
        file_retention_worker,
        "run_file_delete_once",
        fake_delete,
    )

    assert file_retention_worker.run_once(batch_size=25, settings=expected_settings) is True
    assert calls == ["enqueue", "delete"]


@pytest.mark.parametrize(
    ("enqueued", "processed"),
    [pytest.param(1, False, id="enqueue-only"), pytest.param(0, True, id="delete-only")],
)
def test_run_once_reports_progress_when_only_one_stage_succeeds(monkeypatch, enqueued, processed):
    monkeypatch.setattr(
        file_retention_worker,
        "enqueue_expired_export_files",
        lambda **kwargs: {"candidates": enqueued, "enqueued": enqueued, "reused": 0, "skipped": 0},
    )
    monkeypatch.setattr(file_retention_worker, "run_file_delete_once", lambda **kwargs: processed)

    assert file_retention_worker.run_once() is True


def test_run_once_returns_false_when_nothing_is_queued_or_processed(monkeypatch):
    monkeypatch.setattr(
        file_retention_worker,
        "enqueue_expired_export_files",
        lambda **kwargs: {
            "candidates": 0,
            "enqueued": 0,
            "reused": 0,
            "skipped": 0,
        },
    )
    monkeypatch.setattr(
        file_retention_worker,
        "run_file_delete_once",
        lambda **kwargs: False,
    )
    assert file_retention_worker.run_once() is False


def test_main_once_returns_after_one_poll(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["file_retention_worker", "--once"])
    monkeypatch.setattr(file_retention_worker, "run_once", lambda **kwargs: False)
    file_retention_worker.main()


@pytest.mark.parametrize("batch_size", [1, 10_000])
def test_main_once_forwards_batch_size_endpoint(monkeypatch, batch_size):
    poll = Mock(return_value=False)
    monkeypatch.setattr(file_retention_worker, "run_once", poll)
    monkeypatch.setattr(
        sys, "argv", ["file_retention_worker", "--once", "--batch-size", str(batch_size)]
    )

    file_retention_worker.main()

    poll.assert_called_once_with(batch_size=batch_size)


@pytest.mark.parametrize("batch_size", [0, 10_001])
def test_main_rejects_out_of_range_batch_size_before_poll(monkeypatch, capsys, batch_size):
    poll = Mock(return_value=False)
    monkeypatch.setattr(file_retention_worker, "run_once", poll)
    monkeypatch.setattr(
        sys, "argv", ["file_retention_worker", "--once", "--batch-size", str(batch_size)]
    )

    with pytest.raises(SystemExit) as exc:
        file_retention_worker.main()

    assert exc.value.code == 2
    assert "--batch-size must be between 1 and 10000" in capsys.readouterr().err
    poll.assert_not_called()


def test_main_sleeps_after_empty_poll(monkeypatch):
    calls = 0
    sleeps: list[float] = []

    def run_once(**kwargs) -> bool:
        nonlocal calls
        calls += 1
        if calls == 1:
            return False
        raise KeyboardInterrupt

    monkeypatch.setattr(
        sys,
        "argv",
        ["file_retention_worker", "--interval", "0"],
    )
    monkeypatch.setattr(file_retention_worker, "run_once", run_once)
    monkeypatch.setattr(file_retention_worker.time, "sleep", sleeps.append)

    with pytest.raises(KeyboardInterrupt):
        file_retention_worker.main()
    assert sleeps == [0.2]


def test_main_repolls_after_work_and_sleeps_only_after_idle(monkeypatch):
    events = []
    outcomes = iter((True, False))

    def poll(*, batch_size):
        events.append("poll")
        result = next(outcomes, None)
        if result is None:
            raise KeyboardInterrupt
        return result

    def sleep(seconds):
        events.append(("sleep", seconds))

    monkeypatch.setattr(sys, "argv", ["file_retention_worker", "--interval", "3"])
    monkeypatch.setattr(file_retention_worker, "run_once", poll)
    monkeypatch.setattr(file_retention_worker.time, "sleep", sleep)

    with pytest.raises(KeyboardInterrupt):
        file_retention_worker.main()

    assert events == ["poll", "poll", ("sleep", 3.0), "poll"]
