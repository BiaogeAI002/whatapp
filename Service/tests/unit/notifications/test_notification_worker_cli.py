"""Notification worker command-line control flow."""

import sys
from unittest.mock import Mock

import pytest

from app.workers import notification_worker


@pytest.mark.parametrize("batch_size", [1, 7, 1000])
def test_worker_once_passes_batch_size(monkeypatch, batch_size):
    run_once = Mock(return_value=1)
    monkeypatch.setattr(notification_worker, "run_once", run_once)
    monkeypatch.setattr(
        sys,
        "argv",
        ["notification_worker", "--once", "--batch-size", str(batch_size)],
    )

    notification_worker.main()

    run_once.assert_called_once()
    assert run_once.call_args.kwargs["limit"] == batch_size


@pytest.mark.parametrize("batch_size", [0, 1001])
def test_worker_rejects_invalid_batch_size(monkeypatch, capsys, batch_size):
    run_once = Mock()
    monkeypatch.setattr(notification_worker, "run_once", run_once)
    monkeypatch.setattr(
        sys,
        "argv",
        ["notification_worker", "--once", "--batch-size", str(batch_size)],
    )

    with pytest.raises(SystemExit) as error:
        notification_worker.main()

    assert error.value.code == 2
    assert capsys.readouterr().err.rstrip().endswith("--batch-size must be between 1 and 1000")
    run_once.assert_not_called()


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
