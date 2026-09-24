"""密码重置用例（F01 API01）：O 面防枚举发起 + L3 一次性确认（改密吊销全会话）。

发起：命中与否对调用方完全同形——恒 202 {"received": true}（契约"不返回实际用户/
通知结果"）；命中才落 password_reset_tokens 行（明文 token 只存 sha256）与
job_runs 通知意图行。通知外发通道 DEC07 仍 pending：本轮只同步落 succeeded 意图行
不做假 worker、不发真实邮件/短信（docs/delivery/LOGGING-GAP-REPORT.md #8）。
确认：L3 原子 UPDATE 消费（token_hash + consumed_at IS NULL + expires_at>now），
rowcount!=1 再查行定性——已消费 409 STATE_CONFLICT、过期 410 TOKEN_EXPIRED、
未知 404；消费成功后 argon2 重设全局密码，并在**同一事务**吊销该 user 名下全部
active auth_sessions 与 platform_sessions（跨租户 M 会话一并——密码是全局凭据，
裁决 2）。S 会话不直写：其读侧逐请求重验 P 会话状态（P4 机制），P 被吊销即惰性失效。
"""

from datetime import timedelta

from sqlalchemy import select, text

from app import db
from app.core.errors import RATE_LIMITED, RESOURCE_NOT_FOUND, STATE_CONFLICT, TOKEN_EXPIRED
from app.modules.identity import security as sec
from app.modules.identity.models import (
    Membership,
    PasswordResetToken,
    Tenant,
    User,
)
from app.modules.identity.services import jobs as job_svc
from app.modules.identity.services import throttle
from app.modules.identity.services.common import ServiceError, now, rowcount

# 候选值：DEC11/DEC05 冻结前的工程默认，非契约事实——调整只改本常量；
# confirm 分型按 expires_at 列值判定，不做二次 TTL 推算（与邀请 _INVITATION_TTL 同口径）
RESET_TOKEN_TTL = timedelta(minutes=30)

_TOKEN_INVALID_MSG = "重置令牌不存在或已失效"
_TOKEN_CONSUMED_MSG = "重置令牌已被使用"
_TOKEN_EXPIRED_MSG = "重置令牌已过期"


def request_reset(tenant_code: str, email: str) -> None:
    """防枚举发起：命中才写令牌行与通知意图行；未命中零令牌/作业写入，响应完全同形。

    本端点是未认证写放大入口（每次命中 2 行落库），按 P2 登录节流同机制补最小
    节流（P5 记账 2 本步裁决落地）：以提交的 tenant|email 为计数身份，5 次后
    锁 15 分钟回 429 RATE_LIMITED + Retry-After（与登录同参、复用 auth_failure_counters）。
    """
    normalized_email = email.strip().lower()
    with db.session() as session:
        # 计数身份含提交的 tenant|email（账号不存在同样计数）；命中与否对 429 行为
        # 必须逐字节同形——只在命中计数或命中清零都会让锁定本身成为存在性 oracle，
        # 因此每次到达服务层恒计数、业务路径不清零（锁过期由 throttle.check 清零）
        identity = f"{tenant_code}|{normalized_email}"
        retry_after = throttle.check(session, "password_reset", identity)
        if retry_after is not None:
            raise ServiceError(
                RATE_LIMITED,
                "尝试次数过多，请稍后再试",
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        throttle.record_failure(session, "password_reset", identity)
        # 命中条件 = 该租户内 active 成员且账号未停用的邮箱；ORM 列查询保证
        # UUID TypeDecorator 回读成 36 位字符串（text() 裸查会拿到原始字节）
        hit = session.execute(
            select(User.id, Tenant.id)
            .join(Membership, Membership.user_id == User.id)
            .join(Tenant, Tenant.id == Membership.tenant_id)
            .where(
                Tenant.code == tenant_code,
                User.email_normalized == normalized_email,
                Membership.status == "active",
                User.disabled.is_(False),
            )
        ).first()
        if hit is None:
            # 未命中：零令牌/作业写入、不生成令牌明文——响应与命中完全同形，
            # 不给账号/租户存在性 oracle（契约"不返回实际用户/通知结果"）；
            # 节流计数行两分支同写（见上方恒计数注释），不构成存在性信号
            return
        user_id, tenant_id = str(hit[0]), str(hit[1])

        token = sec.new_session_token()
        reset = PasswordResetToken(
            user_id=user_id,
            token_hash=sec.token_hash(token),
            expires_at=now() + RESET_TOKEN_TTL,
            consumed_at=None,  # 消费资格显式置空，由 L3 原子 UPDATE 翻转
        )
        session.add(reset)
        session.flush()
        # 通知意图行与令牌同事务落 succeeded 作业（SM12 同步发放口径）：
        # 外发通道 DEC07 pending，只记账不投递（LOGGING-GAP-REPORT #8）；
        # 匿名 O 面请求没有会话成员可记账——归属 system 身份（tenant_admin 域验证
        # 同款口径），initiator_id 保留命中 user_id 作追溯
        job_svc.complete_job(
            session,
            tenant_id,
            user_id,
            kind="password_reset_notice",
            resource_type="password_reset",
            resource_id=reset.id,
            expected_resource_version=reset.version,
            initiator_type="system",
        )
        session.commit()


def confirm_reset(token: str, new_password: str) -> None:
    """L3 原子消费 + 轮换密码 + 同事务吊销全会话：任一步失败随会话关闭整体回滚，
    令牌不被误消费（与邀请 accept 同一回滚语义）。"""
    token_digest = sec.token_hash(token)
    with db.session() as session:
        # L3 一次性消费：一次 UPDATE 判定资格，重放无显式锁也安全
        consumed = session.execute(
            text(
                "UPDATE password_reset_tokens SET consumed_at=:now, updated_at=:now"
                " WHERE token_hash=:h AND consumed_at IS NULL AND expires_at>:now"
            ),
            {"h": token_digest, "now": now()},
        )
        if rowcount(consumed) != 1:
            # 未命中再查行定性：已消费 409、过期 410 TOKEN_EXPIRED、未知 404 分开报
            row = session.execute(
                select(PasswordResetToken).where(
                    PasswordResetToken.token_hash == token_digest
                )
            ).scalar_one_or_none()
            if row is None:
                raise ServiceError(
                    RESOURCE_NOT_FOUND, _TOKEN_INVALID_MSG, status_code=404
                )
            if row.consumed_at is not None:
                raise ServiceError(
                    STATE_CONFLICT, _TOKEN_CONSUMED_MSG, status_code=409
                )
            raise ServiceError(TOKEN_EXPIRED, _TOKEN_EXPIRED_MSG, status_code=410)

        reset = session.execute(
            select(PasswordResetToken).where(
                PasswordResetToken.token_hash == token_digest
            )
        ).scalar_one()
        user_id = reset.user_id

        # argon2 轮换全局密码：哈希库内不存明文，verify 面即登录口令
        user = session.execute(
            select(User).where(User.id == user_id)
        ).scalar_one()
        user.password_hash = sec.hash_password(new_password)

        # 裁决 2：改密 = 全局凭据变更——同一事务吊销该 user 名下全部活跃 M 会话
        # （跨租户一并，不按 tenant_id 过滤）；raw SQL 显式回写 updated_at（绕过 onupdate）
        session.execute(
            text(
                "UPDATE auth_sessions SET status='revoked', updated_at=:now"
                " WHERE user_id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
            ),
            {"id": user_id, "now": now()},
        )
        # P 会话同口径吊销：platform_sessions 无 user_id 直连，经 platform_memberships 归属；
        # S 会话不在此直写——读侧逐请求重验 P 会话已失效即惰性作废（P4 机制复用）
        session.execute(
            text(
                "UPDATE platform_sessions SET status='revoked', updated_at=:now"
                " WHERE status='active' AND platform_membership_id IN"
                " (SELECT id FROM platform_memberships"
                "  WHERE user_id=UNHEX(REPLACE(:id,'-','')))"
            ),
            {"id": user_id, "now": now()},
        )
        session.commit()
