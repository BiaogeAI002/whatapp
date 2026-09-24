"""Tenant session issuance, current-session reads, restriction, logout, and tenant
switching (single active context: revoke old + issue new in one transaction)."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import db
from app.core.errors import AUTH_REQUIRED, FORBIDDEN
from app.modules.identity import security as sec
from app.modules.identity.models import AuthSession, Membership, Tenant, User
from app.modules.identity.repository import permissions
from app.modules.identity.repository import session_view as build_session_view
from app.modules.identity.services.common import _ZERO_ID, ServiceError, now, rowcount


def effective_session_mode(
    tenant_status: str, current_permissions: set[str], current_mode: str
) -> str | None:
    """Block archived tenants and restrict suspended/expired tenant administrators."""
    if tenant_status == "archived":
        return None
    tenant_blocked = tenant_status in {"suspended", "expired"}
    if current_mode == "restricted":
        return "restricted"
    if not tenant_blocked:
        return "normal"
    if current_permissions & sec.ADMIN_PERMISSIONS:
        return "restricted"
    return None


def issue_session(
    session: Session,
    user: User,
    tenant: Tenant,
    member: Membership,
    *,
    commit: bool = True,
) -> dict[str, Any]:
    if tenant.status == "archived":
        raise ServiceError(sec.TENANT_DISABLED, "租户不可用", status_code=403)
    token = sec.new_session_token()
    session_id = str(uuid.uuid4())
    current_time = now()
    expires_at = current_time + timedelta(hours=24)
    auth_session = AuthSession(
        tenant_id=tenant.id,
        id=session_id,
        user_id=user.id,
        membership_id=member.id,
        token_hash=sec.token_hash(token),
        status="active",
        expires_at=expires_at,
        last_seen_at=current_time,
        authz_version=member.authz_version,
        access_mode=(
            "restricted" if tenant.status in {"suspended", "expired"} else "normal"
        ),
        created_at=current_time,
        updated_at=current_time,
        version=1,
    )
    session.add(auth_session)
    session.flush()
    issued = {
        "token": token,
        "view": build_session_view(session, auth_session, tenant, member),
    }
    if commit:
        session.commit()
    return issued


def read_session(token: str) -> dict[str, Any] | None:
    with db.session() as session:
        auth_session = session.execute(
            select(AuthSession).where(AuthSession.token_hash == sec.token_hash(token))
        ).scalar_one_or_none()
        current_time = now()
        if auth_session is None or auth_session.status != "active":
            return None
        if auth_session.expires_at <= current_time:
            session.execute(
                text(
                    "UPDATE auth_sessions SET status='expired',updated_at=:now "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
                ),
                {
                    "tenant": auth_session.tenant_id,
                    "id": auth_session.id,
                    "now": current_time,
                },
            )
            session.commit()
            return None
        member = session.execute(
            select(Membership).where(
                Membership.tenant_id == auth_session.tenant_id,
                Membership.id == auth_session.membership_id,
            )
        ).scalar_one_or_none()
        tenant = session.execute(
            select(Tenant).where(Tenant.id == auth_session.tenant_id)
        ).scalar_one_or_none()
        user = session.execute(
            select(User).where(User.id == auth_session.user_id)
        ).scalar_one_or_none()
        if (
            member is None
            or member.status != "active"
            or tenant is None
            or user is None
            or user.disabled
            or member.authz_version != auth_session.authz_version
        ):
            return None
        current_permissions = permissions(session, tenant.id, member.id)
        mode = effective_session_mode(
            tenant.status, current_permissions, auth_session.access_mode
        )
        if mode is None:
            return None
        if mode != auth_session.access_mode:
            session.execute(
                text(
                    "UPDATE auth_sessions SET access_mode=:mode,updated_at=:now "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
                ),
                {
                    "mode": mode,
                    "now": current_time,
                    "tenant": auth_session.tenant_id,
                    "id": auth_session.id,
                },
            )
            session.commit()
            auth_session.access_mode = mode
        session.execute(
            text(
                "UPDATE auth_sessions SET last_seen_at=:now "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
            ),
            {
                "tenant": auth_session.tenant_id,
                "id": auth_session.id,
                "now": current_time,
            },
        )
        session.commit()
        return build_session_view(session, auth_session, tenant, member)


def logout(token: str) -> None:
    with db.session() as session:
        result = session.execute(
            text(
                "UPDATE auth_sessions SET status='revoked',updated_at=:now "
                "WHERE token_hash=:token_hash AND status='active'"
            ),
            {"token_hash": sec.token_hash(token), "now": now()},
        )
        session.commit()
        if rowcount(result) != 1:
            raise ServiceError(sec.SESSION_REVOKED, "会话已失效", status_code=401)


# 防枚举固定文案（P5 计划裁决 3）：租户不存在、未加入、成员非 active 三分支
# 统一 403 同码同文——调用方无法据响应推断某租户编码是否存在
_SWITCH_FORBIDDEN_MSG = "无权切换到该租户"


def switch_tenant(current_session_id: str, tenant_code: str) -> dict[str, Any]:
    """切租户上下文（API01 /auth/switch-tenant，计划裁决 3）：目标租户资格校验
    通过后，同一事务撤销当前会话并签发目标租户新会话——换上下文不是并行，
    单一活动租户上下文；DEC11 冻结前为候选口径。"""
    with db.session() as session:
        current = session.execute(
            select(AuthSession).where(AuthSession.id == current_session_id)
        ).scalar_one_or_none()
        if current is None:
            raise ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
        tenant = session.execute(
            select(Tenant).where(Tenant.code == tenant_code)
        ).scalar_one_or_none()
        if tenant is None:
            # 等量空查询（同 login 的 _ZERO_ID 哨兵先例）：租户不存在路径补一条
            # 永空 membership 查询，与"租户存在→查成员"路径语句数对齐，抹平两
            # 失败分支的低强度时序 oracle（宏观时序项仍归 Task 4 记账 4）
            session.execute(
                select(Membership).where(Membership.tenant_id == _ZERO_ID)
            ).scalar_one_or_none()
            member = None
        else:
            member = session.execute(
                select(Membership).where(
                    Membership.tenant_id == tenant.id,
                    Membership.user_id == current.user_id,
                )
            ).scalar_one_or_none()
        # 资格第一关：必须已属于目标租户且成员 active——租户不存在/未加入/
        # invited·disabled·removed 全走同一 403（防枚举不区分失败原因）
        if tenant is None or member is None or member.status != "active":
            raise ServiceError(FORBIDDEN, _SWITCH_FORBIDDEN_MSG, status_code=403)
        user = session.execute(select(User).where(User.id == current.user_id)).scalar_one()
        if user.disabled:
            raise ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
        # 资格第二关：archived 恒不可切；suspended/expired 非管理员同样拒
        # （effective_session_mode 返 None，与登录 TENANT_DISABLED 同口径——
        # restricted 通道只留给目标租户内持管理码的成员）。
        # 评估按新会话口径传 current_mode="normal"：sticky（restricted 不自动升级）
        # 只属同一会话读侧语义，把源会话 access_mode 跨上下文传入会让源租户受限
        # 状态绕过目标租户的非管理员闸（评审 HIGH-1）；通过者由 issue_session
        # 按目标租户状态落 access_mode（suspended/expired → restricted）
        mode = effective_session_mode(
            tenant.status,
            permissions(session, tenant.id, member.id),
            "normal",
        )
        if mode is None:
            raise ServiceError(sec.TENANT_DISABLED, "租户不可用", status_code=403)
        # 换上下文（裁决 3）：先签目标租户新会话，再单行 CAS 撤销当前会话——
        # 两写同一事务提交；CAS 落空（并发撤销/重放）即回滚不发半套上下文
        issued = issue_session(session, user, tenant, member, commit=False)
        revoked = session.execute(
            text(
                "UPDATE auth_sessions SET status='revoked',updated_at=:now "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
            ),
            {"tenant": current.tenant_id, "id": current_session_id, "now": now()},
        )
        if rowcount(revoked) != 1:
            raise ServiceError(sec.SESSION_REVOKED, "会话已失效", status_code=401)
        session.commit()
        return issued
