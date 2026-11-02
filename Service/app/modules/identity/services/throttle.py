"""登录失败节流：按 scope+所提交身份的哈希计数锁定；账号不存在同样计数。
锁定期满自动清零重开；成功认证立即清零。锁阈值/窗口是产品参数，收敛于本文件。"""

from datetime import timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.identity import security as sec
from app.modules.identity.models import AuthFailureCounter
from app.modules.identity.services.common import now

LOCK_THRESHOLD = 5
LOCK_SECONDS = 15 * 60


def _hash(scope: str, raw: str) -> str:
    # | 分隔符假定 tenant_code 不含该字符（uq_tenants_code 语法上未禁止；
    # 若未来放宽需换分隔策略，当前影响仅限不同身份误并进同一计数桶）
    return sec.token_hash(f"{scope}|{raw.strip().lower()}")


def check(session: Session, scope: str, raw: str) -> int | None:
    """已锁定返回剩余秒数；未锁/锁已过期（顺带清零）返回 None。"""
    row = session.execute(
        select(AuthFailureCounter).where(
            AuthFailureCounter.scope == scope,
            AuthFailureCounter.identity_hash == _hash(scope, raw),
        )
    ).scalar_one_or_none()
    if row is None or row.locked_until is None:
        return None
    current = now()
    if row.locked_until <= current:
        # 守卫限定只清"确实仍过期"的行：SELECT 与 UPDATE 之间若他人刚记新失败/新锁，
        # 不能被本次清零抹掉（否则等于放大失败容忍窗）
        session.execute(
            text(
                "UPDATE auth_failure_counters SET failures=0, locked_until=NULL, updated_at=:now "
                "WHERE scope=:scope AND identity_hash=:h "
                "AND locked_until IS NOT NULL AND locked_until<=:now"
            ),
            {"scope": scope, "h": _hash(scope, raw), "now": current},
        )
        session.commit()
        return None
    return max(1, int((row.locked_until - current).total_seconds()))


def record_failure(
    session: Session,
    scope: str,
    raw: str,
    *,
    commit: bool = True,
) -> None:
    """失败 +1；达到阈值置 15 分钟锁定窗。单条 UPSERT 原子完成，无并发竞态。"""
    current = now()
    # ON DUPLICATE KEY UPDATE 赋值从左到右求值：CASE 读到的是 +1 后的新 failures，
    # 两条赋值的先后顺序是"第 5 次失败即置锁"的不变量，重排会把锁静默延到第 6 次
    session.execute(
        text(
            "INSERT INTO auth_failure_counters "
            "(scope, identity_hash, failures, locked_until, updated_at) "
            "VALUES (:scope, :h, 1, NULL, :now) "
            "ON DUPLICATE KEY UPDATE failures=failures+1, "
            "locked_until=CASE WHEN failures>=:threshold THEN :lock_until ELSE locked_until END, "
            "updated_at=:now"
        ),
        {
            "scope": scope,
            "h": _hash(scope, raw),
            "now": current,
            "threshold": LOCK_THRESHOLD,
            "lock_until": current + timedelta(seconds=LOCK_SECONDS),
        },
    )
    if commit:
        session.commit()


def reset(session: Session, scope: str, raw: str, *, commit: bool = True) -> None:
    """清零成功认证计数；组合操作可由调用方统一提交事务。"""
    session.execute(
        text(
            "UPDATE auth_failure_counters SET failures=0, locked_until=NULL, updated_at=:now "
            "WHERE scope=:scope AND identity_hash=:h"
        ),
        {"scope": scope, "h": _hash(scope, raw), "now": now()},
    )
    if commit:
        session.commit()
