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
    settings = SimpleNamespace(
        log_output="stdout", database_url="mysql+pymysql://root:root@127.0.0.1/wa"
    )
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


class _StopWaiting(Exception):
    """测试用：让「永不退出」的等待循环停下来。"""


def _stop_after(monkeypatch, sleeps: list[float], limit: int) -> None:
    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) >= limit:
            raise _StopWaiting

    monkeypatch.setattr(worker.time, "sleep", fake_sleep)


def test_second_instance_waits_for_the_lock_instead_of_exiting(monkeypatch, caplog):
    run_one_called = []
    _patch_worker(monkeypatch, lambda: run_one_called.append(True) or True, lock=None)
    sleeps: list[float] = []
    _stop_after(monkeypatch, sleeps, limit=3)

    with caplog.at_level(logging.ERROR, logger=worker.logger.name):
        with pytest.raises(_StopWaiting):
            worker.main(["--once"])

    assert run_one_called == []
    blocked = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "worker_singleton_blocked"
    ]
    assert len(blocked) == 3
    assert [record.attempt for record in blocked] == [1, 2, 3]
    assert [record.backoff_seconds for record in blocked] == [1.0, 2.0, 4.0]
    # 退避递增，且没有走到 exit 1：第二个实例保持存活。
    assert sleeps == [1.0, 2.0, 4.0]


def test_first_attempt_announces_lock_waiting_before_blocking(monkeypatch, caplog):
    """30s 的 GET_LOCK 等待期间不能静默：Ops 要能看出「在等锁」而不是「没启动」。"""
    seen_at_acquire: dict[str, int] = {}

    def acquire():
        seen_at_acquire["waiting_lines"] = sum(
            1
            for record in caplog.records
            if getattr(record, "event", None) == "worker_singleton_waiting"
        )
        return _LOCK

    _patch_worker(monkeypatch, lambda: True)
    monkeypatch.setattr(worker, "_acquire_singleton", acquire)

    with caplog.at_level(logging.INFO, logger=worker.logger.name):
        assert worker.main(["--once"]) == 0

    assert seen_at_acquire["waiting_lines"] == 1
    waiting = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "worker_singleton_waiting"
    ]
    assert len(waiting) == 1
    assert waiting[0].attempt == 1
    assert waiting[0].backoff_seconds == worker.INITIAL_BACKOFF_SECONDS
    assert waiting[0].lock_timeout_seconds == worker.SINGLETON_LOCK_TIMEOUT_SECONDS
    events = [getattr(record, "event", None) for record in caplog.records]
    assert events.index("worker_singleton_waiting") < events.index("worker_started")


def test_worker_starts_after_the_previous_instance_releases_the_lock(monkeypatch, caplog):
    calls = {"acquire": 0}

    def acquire():
        calls["acquire"] += 1
        return None if calls["acquire"] < 3 else _LOCK

    _patch_worker(monkeypatch, lambda: True)
    monkeypatch.setattr(worker, "_acquire_singleton", acquire)
    sleeps: list[float] = []
    monkeypatch.setattr(worker.time, "sleep", sleeps.append)

    with caplog.at_level(logging.INFO, logger=worker.logger.name):
        assert worker.main(["--once"]) == 0

    assert calls["acquire"] == 3
    assert sleeps == [1.0, 2.0]
    acquired = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "worker_singleton_acquired"
    ]
    assert len(acquired) == 1
    assert acquired[0].attempt == 3


def test_startup_db_outage_backs_off_instead_of_exiting(monkeypatch, caplog):
    _patch_worker(monkeypatch, lambda: False)

    def down():
        raise OperationalError("SELECT GET_LOCK", {}, RuntimeError("db down"))

    monkeypatch.setattr(worker, "_acquire_singleton", down)
    sleeps: list[float] = []
    _stop_after(monkeypatch, sleeps, limit=4)

    with caplog.at_level(logging.ERROR, logger=worker.logger.name):
        with pytest.raises(_StopWaiting):
            worker.main([])

    # DB 不可达时退避重试，而不是瞬时 exit 1 换来 crash-loop。
    assert sleeps == [1.0, 2.0, 4.0, 8.0]
    unavailable = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "worker_db_unavailable"
    ]
    assert [record.attempt for record in unavailable] == [1, 2, 3, 4]
    assert [record.backoff_seconds for record in unavailable] == [1.0, 2.0, 4.0, 8.0]


def test_worker_starts_after_the_database_recovers(monkeypatch, caplog):
    calls = {"acquire": 0}

    def flaky():
        calls["acquire"] += 1
        if calls["acquire"] < 3:
            raise OperationalError("SELECT GET_LOCK", {}, RuntimeError("db down"))
        return _LOCK

    _patch_worker(monkeypatch, lambda: True)
    monkeypatch.setattr(worker, "_acquire_singleton", flaky)
    sleeps: list[float] = []
    monkeypatch.setattr(worker.time, "sleep", sleeps.append)

    with caplog.at_level(logging.INFO, logger=worker.logger.name):
        assert worker.main(["--once"]) == 0

    assert calls["acquire"] == 3
    assert sleeps == [1.0, 2.0]
    acquired = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "worker_singleton_acquired"
    ]
    assert len(acquired) == 1
    assert acquired[0].attempt == 3


def test_singleton_lock_waits_thirty_seconds_before_giving_up(monkeypatch):
    captured: dict[str, object] = {}

    class FakeSession:
        def execute(self, statement, params):
            captured.update(params)
            captured["sql"] = str(statement)

            class Result:
                def scalar_one(self):
                    return 1

            return Result()

        def close(self):
            pass

    monkeypatch.setattr(worker.db, "session", lambda: FakeSession())
    assert worker._acquire_singleton() is not None
    assert captured["name"] == "campaign_worker"
    assert captured["timeout"] == worker.SINGLETON_LOCK_TIMEOUT_SECONDS == 30
    assert "GET_LOCK" in str(captured["sql"])


def test_missing_database_url_exits_as_a_config_error(monkeypatch, caplog):
    run_one_called = []
    _patch_worker(monkeypatch, lambda: run_one_called.append(True) or True)
    monkeypatch.setattr(
        worker,
        "_settings",
        lambda: SimpleNamespace(log_output="stdout", database_url=""),
    )

    with caplog.at_level(logging.ERROR, logger=worker.logger.name):
        assert worker.main(["--once"]) == 1

    assert run_one_called == []
    assert any(
        getattr(record, "event", None) == "worker_config_invalid"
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
    # log_dir 默认相对路径：t03 把仓库挂进容器，开 file handler 会往产品仓库里写。
    assert worker._settings().log_output == "stdout"

    captured = {}
    monkeypatch.setattr(
        worker,
        "configure_logging",
        lambda settings: captured.update(log_output=settings.log_output),
    )
    monkeypatch.setattr(worker, "_acquire_singleton", lambda: object())
    monkeypatch.setattr(worker, "_release_singleton", lambda value: None)
    monkeypatch.setattr(worker, "run_one", lambda: True)
    monkeypatch.setattr(
        worker,
        "_settings",
        lambda: SimpleNamespace(
            log_output="stdout", database_url="mysql+pymysql://root:root@127.0.0.1/wa"
        ),
    )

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


def test_singleton_waiting_event_is_rendered_by_json_formatter():
    record = logging.LogRecord(
        worker.logger.name, logging.INFO, __file__, 1, "ignored", (), None
    )
    record.event = "worker_singleton_waiting"
    record.worker = "campaign_worker"
    record.attempt = 1
    record.backoff_seconds = 1.0
    record.lock_timeout_seconds = 30
    payload = json.loads(JsonFormatter().format(record))
    assert payload["event"] == "worker_singleton_waiting"
    assert payload["msg"] == "Worker waiting for the singleton lock"
    assert payload["lock_timeout_seconds"] == 30
    assert payload["attempt"] == 1


def test_retry_fields_are_rendered_by_json_formatter():
    record = logging.LogRecord(
        worker.logger.name, logging.ERROR, __file__, 1, "ignored", (), None
    )
    record.event = "worker_singleton_blocked"
    record.worker = "campaign_worker"
    record.attempt = 2
    record.backoff_seconds = 2.0
    payload = json.loads(JsonFormatter().format(record))
    assert payload["event"] == "worker_singleton_blocked"
    assert payload["msg"] == "Worker singleton lock not acquired"
    assert payload["attempt"] == 2
    assert payload["backoff_seconds"] == 2.0


def test_db_unavailable_event_is_rendered_by_json_formatter():
    record = logging.LogRecord(
        worker.logger.name, logging.ERROR, __file__, 1, "ignored", (), None
    )
    record.event = "worker_db_unavailable"
    record.worker = "campaign_worker"
    record.attempt = 1
    record.backoff_seconds = 1.0
    payload = json.loads(JsonFormatter().format(record))
    assert payload["msg"] == "Worker cannot reach the database"
    assert payload["attempt"] == 1


def test_lease_renewed_event_is_rendered_by_json_formatter():
    record = logging.LogRecord(
        "app.modules.campaigns.validation",
        logging.INFO,
        __file__,
        1,
        "ignored",
        (),
        None,
    )
    record.event = "worker_lease_renewed"
    record.job_id = "job-1"
    record.campaign_id = "campaign-1"
    record.lease_seconds = 60
    payload = json.loads(JsonFormatter().format(record))
    assert payload["msg"] == "Campaign validation lease renewed"
    assert payload["lease_seconds"] == 60


def test_lease_lost_event_is_rendered_by_json_formatter():
    record = logging.LogRecord(
        "app.modules.campaigns.validation",
        logging.WARNING,
        __file__,
        1,
        "ignored",
        (),
        None,
    )
    record.event = "worker_lease_lost"
    record.job_id = "job-1"
    record.campaign_id = "campaign-1"
    record.lease_generation = 2
    record.lease_stage = "terminal"
    payload = json.loads(JsonFormatter().format(record))
    assert payload["msg"] == "Campaign validation lost its job lease"
    assert payload["lease_stage"] == "terminal"
    assert payload["lease_generation"] == 2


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
