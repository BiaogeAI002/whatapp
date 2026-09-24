"""S 只读路由注册表（API03）：allowed_action → 读路由+视图+脱敏开关的闭合映射。

契约要求"S 可访问的每个只读路由必须显式登记，默认拒绝"——本表是 S 面只读能力的
唯一入口：support_api 只分发本表登记过的动作，方法/路径与挂载路由逐条对齐（闭合
性由测试双向钉死）。新增支持面只读能力必须先在此登记 method/path/view/view_kwargs
四元组；resource_scope 不进注册表——它随每个 S 会话的 grant 现读，分发时传给视图
做行级过滤。download/socket ticket 票证本体属 T12（拟建），评审通过后再追加条目。
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.modules.identity.services import members, organizations

# 注册表视图统一签名：租户内列表用例返回 (行列表, 下一页游标)
SupportListView = Callable[..., tuple[list[dict[str, Any]], str | None]]


@dataclass(frozen=True)
class SupportRoute:
    """注册表条目：method/path 是 S 面挂载面标识，view/view_kwargs 是分发到服务层的
    只读视图与该路由固定的脱敏参数（resource_scope 不在条目内，按会话现读）。"""

    method: str
    path: str
    view: SupportListView
    view_kwargs: dict[str, Any]


SUPPORT_ROUTE_REGISTRY: dict[str, SupportRoute] = {
    "members.read": SupportRoute(
        method="GET",
        path="/support/members",
        # 脱敏等级：S 只见契约 §2 Member 白名单投影（无写侧 version），
        # 联系方式类扩展字段（DEC 收口后的 contact_phone_masked 等）不经此路出网
        view=members.list_members,
        view_kwargs={"redacted": True},
    ),
    "organizations.read": SupportRoute(
        method="GET",
        path="/support/organizations",
        # 组织面同款脱敏投影：S 无写面，version（If-Match CAS 控制）不出 S 响应
        view=organizations.list_organizations,
        view_kwargs={"redacted": True},
    ),
    # 后续能力（消息读取/文件下载）经评审后在此追加；未登记即 403
}
