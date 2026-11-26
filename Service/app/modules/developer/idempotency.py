"""租户内持久幂等记录：读取、过期收口和请求 hash 冲突判定。"""

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import STATE_CONFLICT
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity.services.common import ServiceError, now

DEFAULT_CONFLICT_MESSAGE = "Idempotency-Key 已用于不同请求"


def is_idempotency_scope_conflict(exc: IntegrityError) -> bool:
    """只有幂等作用域唯一键的 1062 才允许回读裁决。

    其他完整性错误（外键、业务唯一键）必须保留 5xx，不能吞成 409。
    """

    args = getattr(getattr(exc, "orig", None), "args", ())
    if not isinstance(args, tuple) or len(args) < 2:
        return False
    return args[0] == 1062 and "uq_idempotency_records_scope" in str(args[1])


def find_idempotency_record(
    session: Session,
    *,
    tenant_id: str,
    member_id: str,
    operation: str,
    key: str,
    request_hash: str,
    conflict_message: str = DEFAULT_CONFLICT_MESSAGE,
    current: bool = False,
) -> IdempotencyRecord | None:
    """返回未过期的幂等记录；过期记录按完整主键删除后视为未命中。

    current=False 时先无锁探测、仅对已存在记录升级行锁，避免并发首次请求在
    缺失键上取间隙锁；current=True 用于已经等待过其他资源锁的路径，必须用
    加锁读看到等待期间其他事务已提交的记录，不能读旧快照。
    请求 hash 不一致统一 409。
    """
    lookup = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == member_id,
        IdempotencyRecord.operation == operation,
        IdempotencyRecord.key == key,
    )
    row = (
        session.execute(lookup.with_for_update()).scalar_one_or_none()
        if current
        else session.execute(lookup).scalar_one_or_none()
    )
    if row is None:
        return None
    if not current:
        row = session.execute(lookup.with_for_update()).scalar_one_or_none()
        if row is None:
            return None
    if row.expires_at <= now():
        # 并发过期重放时另一事务可能已删除同一行；按完整主键（tenant_id, id）
        # 条件删，避免只按 id 误删其他租户同 id 的记录，也避免 ORM 行数告警。
        session.execute(
            delete(IdempotencyRecord).where(
                IdempotencyRecord.tenant_id == tenant_id,
                IdempotencyRecord.id == row.id,
            )
        )
        session.flush()
        return None
    if row.request_hash != request_hash:
        raise ServiceError(STATE_CONFLICT, conflict_message, status_code=409)
    return row
