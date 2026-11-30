"""F11.01-B campaign_dispatch worker entrypoint（单例 + 租约）。"""

from __future__ import annotations

import argparse
import logging
import time

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.modules.campaigns.dispatch import KIND, process_next_dispatch
from app.workers.status import run_status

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Campaign dispatch worker")
    parser.add_argument("--once", action="store_true", help="process at most one job")
    parser.add_argument("--interval", type=float, default=MIN_INTERVAL_SECONDS)
    parser.add_argument("--status", action="store_true", help="print status JSON and exit")
    args = parser.parse_args(argv)

    if args.status:
        return run_status(WORKER_NAME, KIND)

    singleton = _acquire_singleton()
    if singleton is None:
        # 拿不到单例锁不是「正常结束」：退出码 0 会让编排层立刻拉起新进程，
        # 形成反复 GET_LOCK 空的紧循环；用非零退出暴露给编排层退避。
        logger.error(
            "campaign dispatch worker singleton lock is held by another instance"
        )
        return 1
    logger.info("campaign dispatch worker started")
    interval = max(args.interval, MIN_INTERVAL_SECONDS)
    backoff = interval
    try:
        while True:
            worked = run_one()
            if worked:
                if args.once:
                    return 0
                backoff = interval
                continue
            if args.once:
                return 0
            time.sleep(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)
    finally:
        if singleton is not None:
            try:
                singleton.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": SINGLETON_LOCK})
            except Exception:  # pragma: no cover - 关闭路径
                pass
            singleton.close()


if __name__ == "__main__":  # pragma: no cover - 入口
    raise SystemExit(main())
