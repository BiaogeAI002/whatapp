"""Notification worker command-line control flow."""

import sys

import pytest

from app.workers import notification_worker


def test_worker_once_passes_batch_size(monkeypatch):
    calls = []
    monkeypatch.setattr(
        notification_worker,
        "run_once",
        lambda **kwargs: calls.append(kwargs) or 1,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["notification_worker", "--once", "--batch-size", "7"],
    )

    notification_worker.main()

    assert calls[0]["limit"] == 7


def test_worker_rejects_invalid_batch_size(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["notification_worker", "--batch-size", "0"],
    )

    with pytest.raises(SystemExit):
        notification_worker.main()


def test_worker_sleeps_only_when_idle(monkeypatch):
    results = iter((1, 0))
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        raise RuntimeError("stop loop")

    monkeypatch.setattr(
        notification_worker,
        "run_once",
        lambda **_kwargs: next(results),
    )
    monkeypatch.setattr(notification_worker.time, "sleep", sleep)
    monkeypatch.setattr(
        sys,
        "argv",
        ["notification_worker", "--interval", "0.5"],
    )

    with pytest.raises(RuntimeError, match="stop loop"):
        notification_worker.main()

    assert sleeps == [0.5]
