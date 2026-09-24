"""S 支持会话签发/读视图/退出（F03.03 API03、SM01.session）：三重绑定逐请求重验。

换会话是特权动作：签发瞬间把三重绑定全部重验——grant 必须在本租户且未撤销未过期
（越租户 404、已失效 403）、发起方 P 会话此刻仍有效（401）且必须就是 grant 的
被批准人本人（他人借换 403、与撤销同码同文案：问责对象不得漂移）、resource_scope
从 grant 现读进视图（契约"每次请求重验 P 会话、grant 和资源范围"的签发腿）。S 会话 TTL=2 小时
且取 min(签发时刻+2h, grant.expires_at)：短时支持会话不得靠换发续命超出授权期（SM01；
2 小时是 DEC11 冻结前候选值，非契约冻结事实）。读侧逐请求重验同一绑定：任一腿失效
即把会话行惰性置 expired 并按无效处理（路由 401）——失效不等定时任务，读到才知道。
退出只把自己这一行置 revoked（软状态、行保留供审计），撤销后视图立即失效。
token 一律只存 sha256（sec.token_hash，与 M/P 会话同口径），库内绝不落明文。
"""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import db
from app.core.errors import AUTH_REQUIRED, FORBIDDEN, RESOURCE_NOT_FOUND
from app.modules.identity import security as sec
from app.modules.identity.models import (
    PlatformSession,
    SupportAccessGrant,
    SupportSession,
    Tenant,
)
from app.modules.identity.services.common import ServiceError, iso, now, rowcount

# S 会话 TTL 候选值（2 小时）：DEC11 冻结前工程常量，Cookie max_age 与之同源
S_SESSION_TTL = timedelta(hours=2)

_GRANT_NOT_FOUND_MSG = "支持授权不存在"
_GRANT_INVALID_MSG = "支持授权已失效"
_P_SESSION_INVALID_MSG = "会话无效或已过期"
_SESSION_GONE_MSG = "会话已失效"


def _expire_session(session: Session, row: SupportSession, current: Any) -> None:
    # 惰性失效：读到才发现过期/绑定断裂时置 expired（行保留供审计）；
    # CAS 限定 status='active'，并发重复读只落一次状态迁移（SM01.session）
    session.execute(
        text(
            "UPDATE support_sessions SET status='expired',updated_at=:now"
            " WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
            " AND id=UNHEX(REPLACE(:i,'-','')) AND status='active'"
        ),
        {"t": row.tenant_id, "i": row.id, "now": current},
    )
    session.commit()


def _session_view(
    row: SupportSession,
    grant: SupportAccessGrant,
    tenant_code: str,
) -> dict[str, Any]:
    """SupportSessionView 白名单（OPENAPI-31）：只有契约六字段出网；
    tenant_id 是路由推导租户的内部腿，绝不进任何响应 DTO。"""
    return {
        "support_session_id": row.id,
        "grant_id": row.grant_id,
        "tenant_id": row.tenant_id,
        "tenant_code": tenant_code,
        "allowed_actions": list(grant.allowed_actions),
        "resource_scope": grant.resource_scope,
        "expires_at": iso(row.expires_at),
    }


def issue_support_session(
    session: Session,
    *,
    tenant_id: str,
    grant_id: str,
    platform_session_id: str,
) -> dict[str, Any]:
    """P 换发 S 会话：签发瞬间三重绑定全重验，任一失效零写入。

    grant 按 (tenant_id, id) 收口查询——他租户 grant 统一 404 防枚举；撤销/过期 403；
    发起方 P 会话此刻必须仍 active 未过期（登出/过期窗口在此关死）；换会话的 P 必须
    就是 grant.support_user_id 被批准人本人（他人借换 403，与撤销同码同文案）。
    TTL 取 min(当前+2h, grant.expires_at)，短会话不得续命超授权期。返回 {"token","view"}。
    """
    grant = session.execute(
        select(SupportAccessGrant).where(
            SupportAccessGrant.tenant_id == tenant_id,
            SupportAccessGrant.id == grant_id,
        )
    ).scalar_one_or_none()
    if grant is None:
        raise ServiceError(RESOURCE_NOT_FOUND, _GRANT_NOT_FOUND_MSG, status_code=404)
    current = now()
    if grant.revoked_at is not None or grant.expires_at <= current:
        raise ServiceError(FORBIDDEN, _GRANT_INVALID_MSG, status_code=403)
    # 第二腿：换会话的 P 会话此刻仍有效——签发与路由守卫之间的微小窗口在这里关死，
    # 后续读侧（support_session_view）会对同一腿逐请求再验
    platform_session = session.execute(
        select(PlatformSession).where(PlatformSession.id == platform_session_id)
    ).scalar_one_or_none()
    if (
        platform_session is None
        or platform_session.status != "active"
        or platform_session.expires_at <= current
    ):
        raise ServiceError(AUTH_REQUIRED, _P_SESSION_INVALID_MSG, status_code=401)
    # 签发主体同一性：grant 按人批准（support_user_id 进 reason/审计链），换会话的 P
    # 必须就是被批准人本人——他人借换会让问责对象漂移（与"自批按自然人"同类防线）。
    # 文案与撤销/过期 grant 完全同码同文：不区分"非本人"与"已失效"，归属不可枚举
    if platform_session.platform_membership_id != grant.support_user_id:
        raise ServiceError(FORBIDDEN, _GRANT_INVALID_MSG, status_code=403)
    # 第三腿：resource_scope/allowed_actions 从 grant 现读进视图（随 grant 变更即时生效）
    tenant_code = session.execute(
        select(Tenant.code).where(Tenant.id == tenant_id)
    ).scalar_one()
    token = sec.new_session_token()
    row = SupportSession(
        tenant_id=tenant_id,
        id=str(uuid.uuid4()),
        grant_id=grant_id,
        platform_session_id=platform_session_id,
        token_hash=sec.token_hash(token),
        # 状态机显式赋值（库层无默认）：新会话恒 active（SM01.session）
        status="active",
        # TTL=2 小时与 grant 到期取小：短时支持会话不得续命超授权期（SM01）
        expires_at=min(current + S_SESSION_TTL, grant.expires_at),
        created_at=current,
        updated_at=current,
        version=1,
    )
    session.add(row)
    session.flush()
    view = _session_view(row, grant, tenant_code)
    session.commit()
    return {"token": token, "view": view}


def support_session_view(token: str) -> dict[str, Any] | None:
    """按 token 读 S 会话视图：逐请求重验三重绑定，任一腿失效惰性置 expired 后返 None。

    顺序：行自身 active 未过期 → grant 未撤销未过期 → 原 P 会话仍有效。
    任一不满足都先把行置 expired（CAS 限定 active）再返回 None，路由据此回 401——
    撤销 grant/踢掉 P 会话后，既有 S 会话读侧立即失效，不等定时回收（DEC05 读侧先行）。
    """
    with db.session() as session:
        row = session.execute(
            select(SupportSession).where(SupportSession.token_hash == sec.token_hash(token))
        ).scalar_one_or_none()
        current = now()
        if row is None or row.status != "active":
            return None
        if row.expires_at <= current:
            _expire_session(session, row, current)
            return None
        grant = session.execute(
            select(SupportAccessGrant).where(
                SupportAccessGrant.tenant_id == row.tenant_id,
                SupportAccessGrant.id == row.grant_id,
            )
        ).scalar_one_or_none()
        if (
            grant is None
            or grant.revoked_at is not None
            or grant.expires_at <= current
        ):
            _expire_session(session, row, current)
            return None
        platform_session = session.execute(
            select(PlatformSession).where(PlatformSession.id == row.platform_session_id)
        ).scalar_one_or_none()
        if (
            platform_session is None
            or platform_session.status != "active"
            or platform_session.expires_at <= current
        ):
            _expire_session(session, row, current)
            return None
        tenant_code = session.execute(
            select(Tenant.code).where(Tenant.id == row.tenant_id)
        ).scalar_one()
        return _session_view(row, grant, tenant_code)


def revoke_support_session(*, tenant_id: str, support_session_id: str) -> None:
    """S 退出自身会话：按租户+会话收口单行 CAS 置 revoked（行保留供审计）。

    路径 id 与会话自身的比对在路由层完成（只撤自身）；这里 rowcount≠1 意味着
    并发下会话已被撤销/过期——视图此刻已失效，按 401 拒绝而非静默 204。
    """
    with db.session() as session:
        result = session.execute(
            text(
                "UPDATE support_sessions SET status='revoked',updated_at=:now"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                " AND id=UNHEX(REPLACE(:i,'-','')) AND status='active'"
            ),
            {"t": tenant_id, "i": support_session_id, "now": now()},
        )
        session.commit()
        if rowcount(result) != 1:
            raise ServiceError(AUTH_REQUIRED, _SESSION_GONE_MSG, status_code=401)
