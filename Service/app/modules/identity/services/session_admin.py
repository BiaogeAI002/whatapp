"""本人会话清单与撤销（F01 API01，计划裁决 4）：列表恒本人、撤销本人/授权管理员。

从 sessions.py 旁立（计划 ≥300 行拆分阈值）：list_sessions 圈定当前租户内当前用户
的全量会话（含 revoked/expired 终态），稳定排序 created_at,id，行映射只出
id/status/expires_at/last_seen_at 四键白名单——token 与 token_hash 永不出网；
revoke_session 单事务完成行级归属判定与单行 CAS：本人恒可，他人经回调复用路由层
api._require_permission（members.update 种子码），目标限定当前租户（不存在与越
租户同一 SELECT 落空 → 同形 404 防枚举），CAS 落空 → 401 SESSION_REVOKED
（与 P2 logout 同口径）。
"""

from collections.abc import Callable
from typing import Any

from sqlalchemy import select, text

from app import db
from app.core.errors import AUTH_REQUIRED, RESOURCE_NOT_FOUND
from app.modules.identity import security as sec
from app.modules.identity.models import AuthSession
from app.modules.identity.services.common import ServiceError, iso, now, rowcount

_NOT_FOUND_MSG = "会话不存在"


def list_sessions(current_session_id: str) -> list[dict[str, Any]]:
    """本人会话清单（GET /auth/sessions）：当前租户上下文内当前用户的全量会话。

    契约无分页参数（OPENAPI-31 该路径零 query），按租户+本人双圈定单页返回——
    范围天然有界，不给默认无限查询（§1）；行只映射四键白名单。
    """
    with db.session() as session:
        current = session.execute(
            select(AuthSession.tenant_id, AuthSession.user_id).where(
                AuthSession.id == current_session_id
            )
        ).first()
        if current is None:
            # 读侧刚验过会话有效：此处落空只可能是并发终态，按未认证回退
            raise ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
        rows = session.execute(
            select(
                AuthSession.id,
                AuthSession.status,
                AuthSession.expires_at,
                AuthSession.last_seen_at,
            )
            .where(
                AuthSession.tenant_id == current.tenant_id,
                AuthSession.user_id == current.user_id,
            )
            .order_by(AuthSession.created_at, AuthSession.id)
        ).all()
        return [
            {
                "id": row.id,
                "status": row.status,
                "expires_at": iso(row.expires_at),
                "last_seen_at": iso(row.last_seen_at),
            }
            for row in rows
        ]


def revoke_session(
    current_session_id: str,
    target_session_id: str,
    require_permission: Callable[[str], None],
) -> None:
    """撤销会话（DELETE /auth/sessions/{session_id}）：本人恒可、他人须管理码。

    require_permission 由路由注入（api._require_permission 的闭包）：他人路径才回调
    「members.update」——restricted 裁剪、种子码语义与其它 members.update 端点同源，
    服务层不复制权限判定。评审 checklist（P5 记账 13）：新增本函数调用点必须复查
    注入的是真实权限闭包——传空 lambda 即成静默越权面（本人路径不回调，故漏注入
    只在"撤销他人"时暴露）。
    """
    with db.session() as session:
        current = session.execute(
            select(AuthSession).where(AuthSession.id == current_session_id)
        ).scalar_one_or_none()
        if current is None:
            raise ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
        # 行级租户归属：auth_sessions 的 (tenant_id, membership_id) 复合外键保证
        # 会话必属本租户成员——按当前租户圈定目标查询，越租户行与不存在行在同一条
        # SELECT 上落空，两分支同码同文同形（404 防枚举），跨租户指杀到此为止
        target = session.execute(
            select(AuthSession).where(
                AuthSession.tenant_id == current.tenant_id,
                AuthSession.id == target_session_id,
            )
        ).scalar_one_or_none()
        if target is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND_MSG, status_code=404)
        if target.user_id != current.user_id:
            # 撤销他人：契约「本人/授权管理员」——管理权门在此处（已知归属后）触发，
            # 回调失败即 403 FORBIDDEN 权限不足，且先于任何写入
            require_permission("members.update")
        # 单行 CAS（P2 logout 同口径）：只翻 active→revoked，并发撤销/重放落空即 401
        result = session.execute(
            text(
                "UPDATE auth_sessions SET status='revoked',updated_at=:now "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-','')) AND status='active'"
            ),
            {"tenant": target.tenant_id, "id": target_session_id, "now": now()},
        )
        session.commit()
        if rowcount(result) != 1:
            raise ServiceError(sec.SESSION_REVOKED, "会话已失效", status_code=401)
