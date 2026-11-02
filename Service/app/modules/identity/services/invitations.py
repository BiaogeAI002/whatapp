"""成员邀请用例（F02 API02）：202 Job 发放 + L3 原子 accept。

发放：角色同租户校验先于插入（跨租户 role_id 一旦落库，accept 时的授予就是越权）；
token 只存 sha256（O4），明文仅 202 响应信封返回一次；同步发放同事务落 succeeded
作业行（SM12），不做假 worker。
接受：L3 原子 UPDATE 消费（token_hash + consumed_at IS NULL + expires_at>now），
rowcount!=1 再查行定性——已消费 409 STATE_CONFLICT、过期 410 TOKEN_EXPIRED、
未知令牌 404 分开报；同一事务内建号（新身份须设密；已存在 user 拒携密，防邀请
覆盖全局密码）→ 成员行以 invited 落库再迁 active（SM02 激活唯一合法边）→
授予接受时刻仍有效的角色；任一步失败整体回滚，邀请不被误消费。
"""

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    TOKEN_EXPIRED,
    VALIDATION_FAILED,
)
from app.modules.identity import audit, repository
from app.modules.identity import security as sec
from app.modules.identity.models import (
    MemberInvitation,
    MemberRole,
    Membership,
    Role,
    RolePermission,
    User,
)
from app.modules.identity.services import jobs as job_svc
from app.modules.identity.services import members as member_svc
from app.modules.identity.services import roles as roles_svc
from app.modules.identity.services.common import ServiceError, iso, now, rowcount
from app.modules.notifications.service import enqueue_notification

# DATA-MODEL 只要求邀请 expires_at 非空、契约未冻结有效期，7 天是工程默认值
# （不是契约事实；调整只改这里，读取面如实回显列值不做二次判定）
_INVITATION_TTL = timedelta(days=7)

_INV_NOT_FOUND_MSG = "邀请不存在"
_TOKEN_INVALID_MSG = "邀请不存在或已失效"
_CONSUMED_MSG = "邀请已被使用"
_EXPIRED_MSG = "邀请已过期"
_ROLE_STALE_MSG = "邀请中的角色已失效"
_EXISTING_PASSWORD_MSG = "已存在用户不能通过邀请修改密码"
_NEW_PASSWORD_MSG = "新身份接受邀请须设置登录密码"
_ALREADY_MEMBER_MSG = "该用户已是本租户成员"
_LOGIN_TAKEN_MSG = "登录名已被占用"
_LOGIN_EMPTY_MSG = "登录名不能为空"
_INTEGRITY_FALLBACK_MSG = "邀请数据冲突，请刷新后重试"
# 已存在 user 的归属证明失败（契约"须额外完成本人认证"）：缺密与密错分开文案，
# 但同为401 INVALID_CREDENTIALS——文档已固化两种触发，不构成账号存在性泄露
_OWNERSHIP_MISSING_MSG = "已存在用户须提供本人当前密码（current_password）"
_OWNERSHIP_MISMATCH_MSG = "当前密码不正确"


def _conflict_from_integrity(exc: IntegrityError) -> ServiceError:
    # 底层文本只用于判定撞了哪条约束，从而选固定文案；
    # str(IntegrityError) 含 INSERT 参数（P2 泄漏教训），任何情况下不拼进 message
    detail = str(getattr(exc, "orig", exc))
    if "uq_memberships_tenant_login" in detail:
        return ServiceError(STATE_CONFLICT, _LOGIN_TAKEN_MSG, status_code=409)
    if "uq_memberships_tenant_user" in detail:
        return ServiceError(STATE_CONFLICT, _ALREADY_MEMBER_MSG, status_code=409)
    if "fk_member_invitations_org" in detail or "fk_memberships_org" in detail:
        # 预检后组织被并发删除：回滚并报缺失，不把 FK 当作文案
        return ServiceError(
            RESOURCE_NOT_FOUND, member_svc._ORG_NOT_FOUND_MSG, status_code=404
        )
    return ServiceError(STATE_CONFLICT, _INTEGRITY_FALLBACK_MSG, status_code=409)


def _mask_email(email: str) -> str:
    # 脱敏读取面只保留本地段首字符与域名：全址不经该面外泄
    local, _, domain = email.partition("@")
    if not domain:
        return "***"
    return f"{local[:1]}***@{domain}"


def _view(invitation: MemberInvitation) -> dict[str, Any]:
    """InvitationView 白名单（契约补口）：不序列化 token_hash/tenant_id/email 全址。"""
    return {
        "id": invitation.id,
        "email_masked": _mask_email(invitation.email),
        "login_name": invitation.login_name,
        "organization_id": invitation.organization_id,
        "role_ids": sorted(set(invitation.role_ids or [])),
        "expires_at": iso(invitation.expires_at),
        "consumed_at": iso(invitation.consumed_at) if invitation.consumed_at else None,
        "version": invitation.version,
    }


def _assert_login_available(
    session: Session, tenant_id: str, user_id: str, login_name: str
) -> None:
    # 预检两类占位冲突；预检到插入之间的并发窗口由 IntegrityError 兜底同一文案
    if (
        session.execute(
            select(Membership.id).where(
                Membership.tenant_id == tenant_id, Membership.user_id == user_id
            )
        ).scalar_one_or_none()
        is not None
    ):
        raise ServiceError(STATE_CONFLICT, _ALREADY_MEMBER_MSG, status_code=409)
    if (
        session.execute(
            select(Membership.id).where(
                Membership.tenant_id == tenant_id, Membership.login_name == login_name
            )
        ).scalar_one_or_none()
        is not None
    ):
        raise ServiceError(STATE_CONFLICT, _LOGIN_TAKEN_MSG, status_code=409)


def create_invitation(
    tenant_id: str,
    *,
    actor_id: str,
    email: str,
    login_name: str,
    organization_id: str | None,
    role_ids: list[str],
) -> dict[str, Any]:
    """发放邀请：同租户校验先于插入；202 信封只回一次明文令牌，库存 sha256。"""
    cleaned_login = login_name.strip()
    if not cleaned_login:
        raise ServiceError(INVALID_REQUEST, _LOGIN_EMPTY_MSG, status_code=400)
    roles = sorted(set(role_ids))
    with db.session() as session:
        if organization_id is not None:
            member_svc._assert_org_exists(session, tenant_id, organization_id)
        # 角色同租户必须在插入前：跨租户 role_id 一旦落库，accept 时的授予就是越权
        member_svc._validate_role_ids(session, tenant_id, roles)
        # 授权天花板推广到邀请发放侧（记账 14）：绑定角色的权限码并集必须落在
        # 发放者当前权限集内——否则持 members.invite 的低权成员可经邀请铸造高权身份；
        # 拒绝发生在 INSERT 前，不残留邀请行
        if roles:
            requested_codes = {
                row[0]
                for row in session.execute(
                    select(RolePermission.permission_code).where(
                        RolePermission.tenant_id == tenant_id,
                        RolePermission.role_id.in_(roles),
                    )
                )
            }
            roles_svc.assert_grantable(
                repository.permissions(session, tenant_id, actor_id), requested_codes
            )
        token = sec.new_session_token()
        invitation = MemberInvitation(
            tenant_id=tenant_id,
            email=email,
            login_name=cleaned_login,
            organization_id=organization_id,
            role_ids=roles,
            token_hash=sec.token_hash(token),
            expires_at=now() + _INVITATION_TTL,
            consumed_at=None,
        )
        session.add(invitation)
        try:
            session.flush()
            # 邀请邮件与邀请令牌同事务入队：任一步失败都不能留下不可投递的邀请。
            # 明文令牌只存在于短时加密通知载荷，不进入普通日志或查询 DTO。
            enqueue_notification(
                session,
                tenant_id=tenant_id,
                kind="member_invitation",
                recipient=email,
                payload={
                    "recipient": email,
                    "token": token,
                    "login_name": cleaned_login,
                },
                expires_at=invitation.expires_at,
            )
            # 同步完成的发放直接落 succeeded 作业行（SM12）：与邀请 INSERT 同一事务
            job = job_svc.complete_job(
                session,
                tenant_id,
                actor_id,
                kind="member_invitation",
                resource_type="invitation",
                resource_id=invitation.id,
                expected_resource_version=invitation.version,
            )
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise _conflict_from_integrity(exc) from exc
        return {"job": job, "invitation_token": token}


def accept_invitation(
    token: str,
    *,
    login_name: str | None,
    password: str | None,
    current_password: str | None = None,
) -> dict[str, Any]:
    """L3 原子消费 + 建号激活：一次 UPDATE 判定消费资格，重放无显式锁也安全；
    消费之后的任何校验失败都会随会话关闭整体回滚，邀请保持可用。"""
    token_digest = sec.token_hash(token)
    with db.session() as session:
        consumed = session.execute(
            text(
                "UPDATE member_invitations SET consumed_at=:now, updated_at=:now"
                " WHERE token_hash=:h AND consumed_at IS NULL AND expires_at>:now"
            ),
            {"h": token_digest, "now": now()},
        )
        if rowcount(consumed) != 1:
            # 未命中再查行定性：已消费 409、过期 410 TOKEN_EXPIRED、未知 404 分开报
            invitation = session.execute(
                select(MemberInvitation).where(MemberInvitation.token_hash == token_digest)
            ).scalar_one_or_none()
            if invitation is None:
                raise ServiceError(RESOURCE_NOT_FOUND, _TOKEN_INVALID_MSG, status_code=404)
            if invitation.consumed_at is not None:
                raise ServiceError(STATE_CONFLICT, _CONSUMED_MSG, status_code=409)
            raise ServiceError(TOKEN_EXPIRED, _EXPIRED_MSG, status_code=410)
        invitation = session.execute(
            select(MemberInvitation).where(MemberInvitation.token_hash == token_digest)
        ).scalar_one()
        tenant_id = invitation.tenant_id

        # 全局凭据按 email 归一化匹配：已存在 user 与新身份分流
        email_normalized = invitation.email.strip().lower()
        user = session.execute(
            select(User).where(User.email_normalized == email_normalized)
        ).scalar_one_or_none()
        if user is None:
            # 新身份：本人在 accept 当场设密（B20——管理员/平台不代持租户密码）
            if not password:
                raise ServiceError(VALIDATION_FAILED, _NEW_PASSWORD_MSG, status_code=422)
            user = User(
                email_normalized=email_normalized,
                password_hash=sec.hash_password(password),
            )
            session.add(user)
            session.flush()
        else:
            # 已存在 user 携密一律拒绝且绝不写入：邀请是管理员单方发起，
            # 不能凭它覆盖全局密码（契约明文）——先于归属证明判定，带密即422
            if password is not None:
                raise ServiceError(
                    VALIDATION_FAILED, _EXISTING_PASSWORD_MSG, status_code=422
                )
            # 本人归属证明（契约"已存在 user 必须额外完成本人认证"）：
            # 必须携带 current_password 且与全局密码哈希匹配，否则拒绝绑定；
            # 此处任何失败都随会话回滚，令牌不被误消费
            if not current_password:
                raise ServiceError(
                    sec.INVALID_CREDENTIALS, _OWNERSHIP_MISSING_MSG, status_code=401
                )
            if not sec.verify_password(user.password_hash, current_password):
                raise ServiceError(
                    sec.INVALID_CREDENTIALS, _OWNERSHIP_MISMATCH_MSG, status_code=401
                )

        chosen_login = (login_name or "").strip() or invitation.login_name
        _assert_login_available(session, tenant_id, user.id, chosen_login)

        # 角色在消费时刻复验：仍属本租户且未停用才授予（DATA-MODEL——接受事务内授予仍有效角色）
        role_ids = sorted(set(invitation.role_ids or []))
        if role_ids:
            found = session.execute(
                select(func.count())
                .select_from(Role)
                .where(
                    Role.tenant_id == tenant_id,
                    Role.id.in_(role_ids),
                    Role.enabled.is_(True),
                )
            ).scalar_one()
            if found != len(role_ids):
                raise ServiceError(VALIDATION_FAILED, _ROLE_STALE_MSG, status_code=422)
        if invitation.organization_id is not None:
            member_svc._assert_org_exists(session, tenant_id, invitation.organization_id)

        member = Membership(
            tenant_id=tenant_id,
            user_id=user.id,
            login_name=chosen_login,
            organization_id=invitation.organization_id,
            display_name=chosen_login,
            status="invited",
            authz_version=1,
        )
        session.add(member)
        try:
            # flush 执行成员行 INSERT：占位冲突（登录名/user 已是成员的并发窗口）
            # 在这里撞唯一键，与 commit 同一兜底出口转固定文案
            session.flush()
            # SM02 激活唯一合法边：invited 行落库后同事务迁 active；
            # 授权维度变更与状态迁移同规则递增 authz_version/version
            member.status = "active"
            member.authz_version += 1
            member.version += 1
            for role_id in role_ids:
                session.add(
                    MemberRole(
                        tenant_id=tenant_id,
                        membership_id=member.id,
                        role_id=role_id,
                    )
                )
            if role_ids:
                # 邀请接受是成员首次获得角色的事实；接受者就是本次授权 actor。
                audit.record_tenant_audit(
                    session,
                    tenant_id=tenant_id,
                    actor_id=member.id,
                    action="member.roles_changed",
                    resource_type="member",
                    resource_id=member.id,
                    redacted_diff={
                        "before_role_ids": [],
                        "after_role_ids": role_ids,
                    },
                )
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise _conflict_from_integrity(exc) from exc
        return {
            "id": member.id,
            "display_name": member.display_name,
            "organization_id": member.organization_id,
            "status": member.status,
            "role_ids": role_ids,
            "version": member.version,
        }


def get_invitation(tenant_id: str, invitation_id: str) -> dict[str, Any]:
    """邀请脱敏详情：按租户收口（越租户/不存在统一 404 防枚举）。"""
    with db.session() as session:
        invitation = session.execute(
            select(MemberInvitation).where(
                MemberInvitation.tenant_id == tenant_id,
                MemberInvitation.id == invitation_id,
            )
        ).scalar_one_or_none()
        if invitation is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _INV_NOT_FOUND_MSG, status_code=404)
        return _view(invitation)
