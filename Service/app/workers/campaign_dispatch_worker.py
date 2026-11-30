"""F11.01-B campaign_dispatch worker entrypoint（单例 + 租约）。"""

from __future__ import annotations

import logging
import time

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.modules.campaigns.dispatch import process_next_dispatch

logger = logging.getLogger("app.workers.campaign_dispatch_worker")

WORKER_NAME = "campaign_dispatch_worker"
SINGLETON_LOCK = "campaign_dispatch_worker"
SINGLETON_LOCK_TIMEOUT_SECONDS = 30
MIN_INTERVAL_SECONDS = 0.2
MAX_BACKOFF_SECONDS = 30.0


def _settings() -> Settings:
    return Settings(log_output="stdout")


def _acquire_singleton() -> Session | None:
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


def run_one() -> bool:
    return process_next_dispatch(_settings())


def main() -> int:
    singleton = _acquire_singleton()
    if singleton is None:
        logger.info("campaign dispatch worker waiting for singleton lock")
        return 0
    logger.info("campaign dispatch worker started")
    backoff = MIN_INTERVAL_SECONDS
    try:
        while True:
            worked = run_one()
            if worked:
                backoff = MIN_INTERVAL_SECONDS
                continue
            time.sleep(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)
    finally:
        if singleton is not None:
            try:
                singleton.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": SINGLETON_LOCK})
            except Exception:  # pragma: no cover - 关闭路径
                pass
            singleton.close()
    return 0


if __name__ == "__main__":  # pragma: no cover - 入口
    raise SystemExit(main())
