"""Tenant session issuance, current-session reads, restriction, logout, and tenant
switching (single active context: revoke old + issue new in one transaction)."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import AUTH_REQUIRED, FORBIDDEN, RATE_LIMITED
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyError
from app.modules.identity.models import AuthSession, Membership, Tenant, User
from app.modules.identity.repository import permissions
from app.modules.identity.repository import session_view as build_session_view
from app.modules.identity.services import throttle
from app.modules.identity.services.common import _ZERO_ID, ServiceError, keyring, now, rowcount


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
    mfa_verified: bool,
    commit: bool = True,
) -> dict[str, Any]:
    """签发 M 会话。mfa_verified 必须由调用方按登录路径显式给值（管理员 MFA 登录 1、
    非管理员直登 0、switch 继承源会话）——列无隐式默认，签名也不给默认，缺赋值会当场报错。"""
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
        mfa_verified=mfa_verified,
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

# 管理员上下文 step-up 固定文案（DEC11 ② 裁决 1/5）：目标有效权限命中
# ADMIN_PERMISSIONS 而当前会话未验证时的唯一 403 文案，必须带 step-up 指路——
# 不细分"目标是管理员"与其他拒绝面细节，调用方只拿到同一条处置指引
_SWITCH_STEP_UP_MSG = "切换到管理员上下文需先完成 MFA 二次验证（POST /auth/mfa/step-up）"

# step-up 节流身份 scope（P2/P5 先例：5 次/15 分钟 → 429 RATE_LIMITED+Retry-After）：
# 按 user_id 计数而非 session_id——同一账号换会话不能重置猜测预算
_STEP_UP_THROTTLE_SCOPE = "mfa_stepup"

# 无 MFA 绑定的 step-up 固定文案（裁决 3）：指路先完成绑定，不绕道 enrollment
_STEP_UP_NO_BINDING_MSG = "尚未绑定 MFA，请先完成 MFA 绑定后再重试"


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
        target_permissions = permissions(session, tenant.id, member.id)
        mode = effective_session_mode(tenant.status, target_permissions, "normal")
        if mode is None:
            raise ServiceError(sec.TENANT_DISABLED, "租户不可用", status_code=403)
        # MFA step-up 闸（DEC11 ②）：目标是管理员上下文（有效权限 ∩ ADMIN_PERMISSIONS
        # 非空，与 P1 登录必 MFA 判定同一来源，不造新判定）且当前会话未完成二次验证
        # → 403 固定文案指路 step-up；restricted 降级路径同在闸内（进受限租户的管理员
        # 也是管理员上下文）。非管理员目标不看该标记；判定放在资格/租户状态之后，
        # 避免把 archived/未加入分支的既有拒绝面改写成 step-up 文案
        if target_permissions & sec.ADMIN_PERMISSIONS and not current.mfa_verified:
            raise ServiceError(FORBIDDEN, _SWITCH_STEP_UP_MSG, status_code=403)
        # 换上下文（裁决 3）：先签目标租户新会话，再单行 CAS 撤销当前会话——
        # 两写同一事务提交；CAS 落空（并发撤销/重放）即回滚不发半套上下文。
        # 新会话继承源会话的 mfa_verified：step-up 状态跟着用户走完这一次切换，
        # 但只在换出的这一行上继续有效，不回写其他会话
        issued = issue_session(
            session, user, tenant, member, mfa_verified=current.mfa_verified, commit=False
        )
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


def step_up_mfa(session_id: str, code: str, *, settings: Settings | None = None) -> None:
    """MFA 二次验证（API01 /auth/mfa/step-up，DEC11 ②）：校验当前会话用户的 TOTP，
    单行 CAS 把该会话 mfa_verified 置 1——**只升当前会话行**，不跨会话/跨租户传播。
    失败计数走既有 throttle（scope="mfa_stepup"，5 次/15 分钟）；并发撤销/重放使 CAS
    落空 → 401 SESSION_REVOKED（P2 logout 同口径）。"""
    with db.session() as session:
        current = session.execute(
            select(AuthSession).where(AuthSession.id == session_id)
        ).scalar_one_or_none()
        if current is None or current.status != "active":
            raise ServiceError(sec.SESSION_REVOKED, "会话已失效", status_code=401)
        user = session.execute(select(User).where(User.id == current.user_id)).scalar_one()
        if user.disabled:
            raise ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
        # 无 MFA 绑定 → 403 固定文案指路绑定（裁决 3）：绑定属登录挑战语义，
        # 不在 step-up 里绕道 enrollment；该分支也就不消耗节流计数
        if not user.mfa_secret_ref:
            raise ServiceError(FORBIDDEN, _STEP_UP_NO_BINDING_MSG, status_code=403)
        # 节流前置：验码前先看锁，锁定期间连验证码都不比对（429 + Retry-After）
        retry_after = throttle.check(session, _STEP_UP_THROTTLE_SCOPE, user.id)
        if retry_after is not None:
            raise ServiceError(
                RATE_LIMITED, "尝试次数过多，请稍后再试", status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        try:
            secret = keyring(settings).decrypt(user.mfa_secret_ref, context=f"user-mfa:{user.id}")
        except SecretKeyError as exc:
            raise ServiceError(sec.SERVICE_UNAVAILABLE, "MFA 凭据不可用", status_code=503) from exc
        if not sec.totp_verify(secret, code):
            throttle.record_failure(session, _STEP_UP_THROTTLE_SCOPE, user.id)
            raise ServiceError(sec.MFA_CODE_INVALID, "验证码不正确", status_code=401)
        # 成功清零与会话 CAS 同事务；CAS 落空时不能清掉账号共享失败预算。
        throttle.reset(session, _STEP_UP_THROTTLE_SCOPE, user.id, commit=False)
        verified = session.execute(
            text(
                "UPDATE auth_sessions SET mfa_verified=1,updated_at=:now "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
            ),
            {"tenant": current.tenant_id, "id": session_id, "now": now()},
        )
        if rowcount(verified) != 1:
            # 会话在验码期间被并发撤销：回滚不落半套状态（401 分型同 P2 logout）
            session.rollback()
            raise ServiceError(sec.SESSION_REVOKED, "会话已失效", status_code=401)
        session.commit()
