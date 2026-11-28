"""F20.02-B1 retention worker loop and command entrypoint behavior."""

import sys

import pytest

from app.workers import file_retention_worker


def test_run_once_enqueues_then_drains_one_delete_job(monkeypatch):
    calls: list[str] = []

    def fake_enqueue(**kwargs):
        calls.append("enqueue")
        return {
            "candidates": 1,
            "enqueued": 1,
            "reused": 0,
            "skipped": 0,
        }

    def fake_delete(**kwargs):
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

    assert file_retention_worker.run_once(batch_size=25) is True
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
