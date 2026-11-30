"""F11.01-A campaign validation worker entrypoint.

当前切片只处理 `campaign_validate`。message_template_sync 在 provider 不支持
模板能力时由同步 API 直接落 failed 作业，不经过本 worker。
"""

import argparse
import logging
import time

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.logging import configure_logging
from app.modules.campaigns.validation import process_next_campaign_validation
from app.modules.translations import models as _translation_models  # noqa: F401  # F07.03 表注册
from app.workers.status import run_status

logger = logging.getLogger("app.workers.campaign_worker")

WORKER_NAME = "campaign_worker"
JOB_KIND = "campaign_validate"
SINGLETON_LOCK = "campaign_worker"
# GET_LOCK 最多等 30s；拿不到说明另一个实例在干活，不是失败。
SINGLETON_LOCK_TIMEOUT_SECONDS = 30
INITIAL_BACKOFF_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 30.0
MAX_CONSECUTIVE_FAILURES = 5
MIN_INTERVAL_SECONDS = 0.2


def _settings() -> Settings:
    # 日志只走 stdout：t03 把仓库挂进容器，file handler 会往产品仓库里写。
    return Settings(log_output="stdout")


def run_one() -> bool:
    return process_next_campaign_validation()


def _acquire_singleton() -> Session | None:
    """Hold a MySQL named lock on one connection for the worker lifetime."""
    session = db.session()
    try:
        acquired = session.execute(
            text("SELECT GET_LOCK(:name, :timeout)"),
            {"name": SINGLETON_LOCK, "timeout": SINGLETON_LOCK_TIMEOUT_SECONDS},
        ).scalar_one()
    except Exception:
        session.close()
        raise
    if acquired != 1:
        session.close()
        return None
    return session


def _release_singleton(session: Session | None) -> None:
    if session is None:
        return
    try:
        session.execute(
            text("SELECT RELEASE_LOCK(:name)"), {"name": SINGLETON_LOCK}
        )
    except SQLAlchemyError:
        pass
    finally:
        session.close()


def _log(
    level: int,
    event: str,
    message: str,
    *,
    exc_info: bool = False,
    **fields: object,
) -> None:
    logger.log(
        level,
        message,
        exc_info=exc_info,
        extra={"event": event, "worker": WORKER_NAME, **fields},
    )


def _wait_for_singleton() -> Session:
    """Wait for the singleton lock instead of exiting.

    「另一个实例在干活」是良性条件，不是失败：返回非 0 在
    `restart: unless-stopped` 下只会变成「重启→仍拿不到→再 exit」的紧循环。
    拿不到就退避重试，进程保持存活，等前一个实例释放锁再接手。
    """
    backoff = INITIAL_BACKOFF_SECONDS
    attempt = 0
    while True:
        attempt += 1
        if attempt == 1:
            # `GET_LOCK` 会阻塞最多 30s；先打「在等锁」，否则这段时间进程是静默的，
            # Ops 无法区分「等锁」和「没启动」。拿不到锁仍由下面的 blocked 行报。
            _log(
                logging.INFO,
                "worker_singleton_waiting",
                "campaign worker is waiting for the singleton lock",
                attempt=attempt,
                backoff_seconds=backoff,
                lock_timeout_seconds=SINGLETON_LOCK_TIMEOUT_SECONDS,
            )
        try:
            lock = _acquire_singleton()
        except SQLAlchemyError:
            # 启动时 DB 就不可达与循环内 DB 故障同语义：退避重试，不瞬时退出。
            _log(
                logging.ERROR,
                "worker_db_unavailable",
                "campaign worker cannot reach the database; retrying",
                exc_info=True,
                attempt=attempt,
                backoff_seconds=backoff,
            )
        else:
            if lock is not None:
                if attempt > 1:
                    _log(
                        logging.INFO,
                        "worker_singleton_acquired",
                        "campaign worker acquired the singleton lock",
                        attempt=attempt,
                    )
                return lock
            _log(
                logging.ERROR,
                "worker_singleton_blocked",
                "campaign worker singleton lock is held by another instance; retrying",
                attempt=attempt,
                backoff_seconds=backoff,
            )
        time.sleep(backoff)
        backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Campaign validation worker")
    parser.add_argument("--once", action="store_true", help="process at most one job")
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--status", action="store_true", help="print status JSON and exit")
    args = parser.parse_args(argv)

    if args.status:
        return run_status(WORKER_NAME, JOB_KIND)

    settings = _settings()
    configure_logging(settings)
    if not settings.database_url:
        # 重试不会自愈的配置错误：直接退出，让编排层暴露问题。
        _log(
            logging.ERROR,
            "worker_config_invalid",
            "campaign worker requires DATABASE_URL",
        )
        return 1

    interval = max(args.interval, MIN_INTERVAL_SECONDS)
    lock = _wait_for_singleton()

    _log(
        logging.INFO,
        "worker_started",
        "campaign worker started",
        interval_seconds=interval,
    )
    failures = 0
    try:
        while True:
            try:
                processed = run_one()
                failures = 0
            except Exception:
                failures += 1
                _log(
                    logging.ERROR,
                    "worker_iteration_failed",
                    "campaign worker iteration failed",
                    exc_info=True,
                    consecutive_failures=failures,
                )
                if args.once or failures >= MAX_CONSECUTIVE_FAILURES:
                    _log(
                        logging.ERROR,
                        "worker_exiting",
                        "campaign worker exiting after repeated failures",
                        consecutive_failures=failures,
                    )
                    return 1
                time.sleep(interval)
                continue
            if args.once:
                return 0
            if not processed:
                time.sleep(interval)
    finally:
        _release_singleton(lock)


if __name__ == "__main__":
    raise SystemExit(main())
