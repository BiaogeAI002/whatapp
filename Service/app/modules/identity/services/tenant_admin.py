"""P 面租户元数据与域名验证意图用例（F02 API02）。

租户创建只落 tenants 单行：CreateTenant 的 plan_id/admin_email 契约必填，但
DATA-MODEL-SPEC §3.1 的 tenants 无对应列——plan_id 属套餐域 T11（未建，DEC09
pending），admin_email 的初始管理员开通语义（密码/登录名/角色绑定）契约未定义；
两者在入口按 schema 校验格式后不校验存在性、不落库（存储与开通语义拟建），
同 code 冲突零部分写入（AC02.01 不生成部分成员/套餐）。命名空间 head 初始化依赖
settings 域（configuration_heads 未建）——拟建，本轮不假装初始化。
域名创建只登记验证意图：host 落库、库存 token 的 sha256，明文 TXT 目标值仅
201 响应返回一次；verified_at/enabled 保持未验证态，创建入口不发起任何对用户
host/URL 的网络请求。verify 创建或复用 platform_job_runs；独立 worker 只查询
精确 host 的 TXT，持有可信证据后才启用域名并完成任务。
"""

import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.errors import (
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VERSION_CONFLICT,
)
from app.modules.identity import repository
from app.modules.identity import security as sec
from app.modules.identity.models import Tenant, TenantDomain
from app.modules.identity.services.common import ServiceError, iso, rowcount
from app.modules.platform_jobs import service as platform_job_svc
from app.modules.platform_jobs.domain_verification import DOMAIN_TXT_PREFIX
from app.modules.platform_jobs.models import PlatformJobRun

_TENANT_NOT_FOUND_MSG = "租户不存在"
_DOMAIN_NOT_FOUND_MSG = "域名不存在"
_CODE_TAKEN_MSG = "租户代码已存在"
_HOST_TAKEN_MSG = "域名已存在"
_INTEGRITY_FALLBACK_MSG = "租户数据冲突，请刷新后重试"
_DOMAIN_INTEGRITY_FALLBACK_MSG = "域名数据冲突，请刷新后重试"
_VERSION_MSG = "版本不匹配，请重新读取后重试"
# SM02.tenant：archived 不恢复为 active，重新开通需明确迁移规格——归档即终态
_ARCHIVED_MSG = "归档租户不能改回其他状态"
# 与 repository.created_at_cursor_page 同文案（§1 游标口径：锚点失效/格式非法统一 400）
_BAD_CURSOR_MSG = "cursor 无效或已失效"

_CODE_MAX = 32
_NAME_MAX = 80
# PATCH 白名单：路由按 DTO 显式挑字段，服务层再拒未知键（双层防越权写列）。
# plan_id 在白名单内但 tenants 无该列——消费白名单与 CAS、不进 UPDATE 值（DEC09 拟建）
_CHANGE_KEYS = frozenset(
    {"name", "description", "timezone", "expires_at", "status", "plan_id"}
)
_DOMAIN_JOB_KIND = "domain_verification"
_DOMAIN_ALREADY_VERIFIED_MSG = "域名已验证"

_VERSION_STALE_DETAILS = [{"field": "version", "reason": "stale"}]


def _clean_required(value: str, *, label: str, max_len: int) -> str:
    cleaned = value.strip()
    # VARCHAR 列宽超限会变成 MySQL Data too long 冒充 500：应用层先拒（同组织服务口径）
    if not cleaned:
        raise ServiceError(INVALID_REQUEST, f"{label}不能为空", status_code=400)
    if len(cleaned) > max_len:
        raise ServiceError(
            INVALID_REQUEST, f"{label}不能超过 {max_len} 个字符", status_code=400
        )
    return cleaned


def _naive_utc(value: datetime | None) -> datetime | None:
    # 库内统一 UTC 无时区（D02）：带偏移输入转 UTC，裸时间按 UTC 解释
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


def _view(tenant: Tenant) -> dict[str, Any]:
    """Tenant DTO 白名单（OPENAPI-31 Tenant）：无 plan_id/admin_email，不序列化 ORM 整体。"""
    return {
        "id": tenant.id,
        "code": tenant.code,
        "name": tenant.name,
        "description": tenant.description,
        "status": tenant.status,
        "timezone": tenant.timezone,
        "expires_at": iso(tenant.expires_at) if tenant.expires_at else None,
        "version": tenant.version,
    }


def _domain_view(domain: TenantDomain) -> dict[str, Any]:
    """DomainView 白名单：只回 id/host/verified_at/enabled/version，
    不出 tenant_id 与 verification_hash（哈希与明文目标值都不出网）。"""
    return {
        "id": domain.id,
        "host": domain.host,
        "verified_at": iso(domain.verified_at) if domain.verified_at else None,
        "enabled": domain.enabled,
        "version": domain.version,
    }


def _code_taken(session: Session, code: str) -> bool:
    # 查重抽成独立函数：TOCTOU 并发用例可替换它，复现"预检通过、INSERT 撞唯一键"窗口
    return (
        session.execute(select(Tenant.id).where(Tenant.code == code)).scalar_one_or_none()
        is not None
    )


def _host_taken(session: Session, host: str) -> bool:
    # host 全局唯一（O3）：查重不带 tenant——跨租户撞名同文案，不泄露归属租户
    return (
        session.execute(select(TenantDomain.id).where(TenantDomain.host == host))
        .scalar_one_or_none()
        is not None
    )


def _conflict_from_tenant_integrity(exc: IntegrityError) -> ServiceError:
    # 底层文本只用于判定撞了哪条约束，从而选固定文案；
    # str(IntegrityError) 含 INSERT 参数（P2 泄漏教训），任何情况下不拼进 message
    detail = str(getattr(exc, "orig", exc))
    if "uq_tenants_code" in detail:
        return ServiceError(STATE_CONFLICT, _CODE_TAKEN_MSG, status_code=409)
    return ServiceError(STATE_CONFLICT, _INTEGRITY_FALLBACK_MSG, status_code=409)


def _conflict_from_domain_integrity(exc: IntegrityError) -> ServiceError:
    # 同上：只认约束名选固定文案，str(exc) 永不进 message
    detail = str(getattr(exc, "orig", exc))
    if "uq_tenant_domains_host" in detail:
        return ServiceError(STATE_CONFLICT, _HOST_TAKEN_MSG, status_code=409)
    return ServiceError(STATE_CONFLICT, _DOMAIN_INTEGRITY_FALLBACK_MSG, status_code=409)


def list_tenants(
    *, limit: int, cursor: str | None
) -> tuple[list[dict[str, Any]], str | None]:
    """P 面租户列表（G 表无租户谓词）：游标口径与 repository.created_at_cursor_page
    一致——锚点必须仍存在，他租户锚点/格式非法统一 400；该函数要求 tenant_id，
    G 表不适用故本表自拼。"""
    with db.session() as session:
        stmt = select(Tenant)
        if cursor is not None:
            try:
                anchor_id = str(uuid.UUID(cursor))
            except ValueError as exc:
                raise ServiceError(
                    INVALID_REQUEST, _BAD_CURSOR_MSG, status_code=400
                ) from exc
            anchor = session.execute(
                select(Tenant.created_at).where(Tenant.id == anchor_id)
            ).scalar_one_or_none()
            if anchor is None:
                raise ServiceError(INVALID_REQUEST, _BAD_CURSOR_MSG, status_code=400)
            stmt = stmt.where(
                or_(
                    Tenant.created_at > anchor,
                    and_(Tenant.created_at == anchor, Tenant.id > anchor_id),
                )
            )
        rows = list(
            session.execute(
                stmt.order_by(Tenant.created_at, Tenant.id).limit(limit + 1)
            )
            .scalars()
            .all()
        )
    page = rows[:limit]
    next_cursor = page[-1].id if len(rows) > limit else None
    return [_view(tenant) for tenant in page], next_cursor


def get_tenant(tenant_id: str) -> dict[str, Any]:
    """租户详情：不存在统一 404（P 显式路径 id，无跨租户枚举面）。"""
    with db.session() as session:
        tenant = session.execute(
            select(Tenant).where(Tenant.id == tenant_id)
        ).scalar_one_or_none()
        if tenant is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _TENANT_NOT_FOUND_MSG, status_code=404)
        return _view(tenant)


def create_tenant(
    *,
    code: str,
    name: str,
    timezone: str,
    plan_id: str,
    admin_email: str,
    expires_at: datetime | None,
) -> dict[str, Any]:
    """创建租户（CreateTenant → 201 Tenant）：见模块 docstring——plan_id/admin_email
    契约必填透传，只做边界格式校验，不校验存在性、不落库（套餐列与初始管理员开通
    语义均未获批准/未建，DEC09 关联）；同 code 冲突零部分写入。"""
    cleaned_code = _clean_required(code, label="租户代码", max_len=_CODE_MAX)
    cleaned_name = _clean_required(name, label="租户名称", max_len=_NAME_MAX)
    # 透传字段显式消费：接受而不落库是刻意行为（tenants 无列），不是遗漏
    _ = (plan_id, admin_email)
    with db.session() as session:
        if _code_taken(session, cleaned_code):
            raise ServiceError(STATE_CONFLICT, _CODE_TAKEN_MSG, status_code=409)
        tenant = Tenant(
            code=cleaned_code,
            name=cleaned_name,
            timezone=timezone,
            expires_at=_naive_utc(expires_at),
        )
        session.add(tenant)
        try:
            session.flush()
            from app.modules.settings.service import initialize_namespace_defaults

            initialize_namespace_defaults(
                session,
                tenant.id,
                tenant.name,
                tenant.description,
            )
            session.commit()
        except IntegrityError as exc:
            # 预检到落库之间他者抢先：唯一键兜底，回滚后与预检拒绝同语义同文案
            session.rollback()
            raise _conflict_from_tenant_integrity(exc) from exc
        return _view(tenant)


def update_tenant(
    tenant_id: str, *, expected_version: int, changes: dict[str, Any]
) -> dict[str, Any]:
    """修改租户（PATCH + If-Match CAS）：白名单外键拒绝；archived 终态（SM02）拒绝
    改回其他状态；plan_id 只消费不落库；单条 UPDATE 带版本谓词兜住最后并发窗口。"""
    unknown = set(changes) - _CHANGE_KEYS
    if unknown:
        raise ServiceError(
            INVALID_REQUEST, f"不支持的修改字段: {sorted(unknown)}", status_code=400
        )

    with db.session() as session:
        tenant = session.execute(
            select(Tenant).where(Tenant.id == tenant_id)
        ).scalar_one_or_none()
        if tenant is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _TENANT_NOT_FOUND_MSG, status_code=404)
        if tenant.version != expected_version:
            raise ServiceError(
                VERSION_CONFLICT,
                _VERSION_MSG,
                status_code=409,
                details=_VERSION_STALE_DETAILS,
            )
        # SM02.tenant 终态守卫：离开 archived 一律 409（重新开通需明确迁移规格）
        if (
            "status" in changes
            and tenant.status == "archived"
            and changes["status"] != "archived"
        ):
            raise ServiceError(STATE_CONFLICT, _ARCHIVED_MSG, status_code=409)
        if not changes:
            # 空 PATCH 不叠版本：CAS 头已校验，但没有任何字段被改写
            return _view(tenant)

        new_name = (
            _clean_required(changes["name"], label="租户名称", max_len=_NAME_MAX)
            if "name" in changes
            else tenant.name
        )
        new_description = (
            changes["description"] if "description" in changes else tenant.description
        )
        new_timezone = changes["timezone"] if "timezone" in changes else tenant.timezone
        new_expires = (
            _naive_utc(changes["expires_at"])
            if "expires_at" in changes
            else tenant.expires_at
        )
        new_status = changes["status"] if "status" in changes else tenant.status
        # changes 含 plan_id 时不产生任何列值：无列可写（DEC09/T11 拟建），
        # 仅推进 version 消费本次 CAS——客户端拿到新 ETag，套餐值待建列后补记

        values: dict[str, Any] = {"version": expected_version + 1}
        if "name" in changes:
            values["name"] = new_name
        if "description" in changes:
            values["description"] = new_description
        if "timezone" in changes:
            values["timezone"] = new_timezone
        if "expires_at" in changes:
            values["expires_at"] = new_expires
        if "status" in changes:
            values["status"] = new_status
        try:
            result = session.execute(
                update(Tenant)
                .where(Tenant.id == tenant_id, Tenant.version == expected_version)
                .values(**values)
                .execution_options(synchronize_session=False)
            )
            if rowcount(result) != 1:
                # 预检后版本被并发改写：单条 UPDATE 带版本谓词兜住最后窗口
                raise ServiceError(
                    VERSION_CONFLICT,
                    _VERSION_MSG,
                    status_code=409,
                    details=_VERSION_STALE_DETAILS,
                )
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise _conflict_from_tenant_integrity(exc) from exc
        # version 谓词通过后，预检读到的未变更列与 UPDATE 后行内容一致，
        # 按变更集拼装返回值（code 不可变，直接取预检读）
        return {
            "id": tenant.id,
            "code": tenant.code,
            "name": new_name,
            "description": new_description,
            "status": new_status,
            "timezone": new_timezone,
            "expires_at": iso(new_expires) if new_expires else None,
            "version": expected_version + 1,
        }


def list_domains(
    tenant_id: str, *, limit: int, cursor: str | None
) -> tuple[list[dict[str, Any]], str | None]:
    """本租户域名列表（M/P 共用）：tenant 不存在先 404（P 路径防裸 id 探测），
    分页复用 repository.created_at_cursor_page 的租户内游标口径。"""
    with db.session() as session:
        exists = session.execute(
            select(Tenant.id).where(Tenant.id == tenant_id)
        ).scalar_one_or_none()
        if exists is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND, _TENANT_NOT_FOUND_MSG, status_code=404
            )
        page, next_cursor = repository.created_at_cursor_page(
            session, TenantDomain, tenant_id, limit=limit, cursor=cursor
        )
    return [_domain_view(domain) for domain in page], next_cursor


def create_domain(tenant_id: str, host: str) -> dict[str, Any]:
    """创建域名验证意图（→ 201 DomainCreateView）：host 已由 DTO 规范化（小写/禁通配/
    标签合法）。只落未验证行（verified_at=NULL、enabled=false），明文 TXT 目标值
    仅本次响应返回，库内存 sha256；全程不发起任何网络请求。"""
    with db.session() as session:
        exists = session.execute(
            select(Tenant.id).where(Tenant.id == tenant_id)
        ).scalar_one_or_none()
        if exists is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND, _TENANT_NOT_FOUND_MSG, status_code=404
            )
        if _host_taken(session, host):
            raise ServiceError(STATE_CONFLICT, _HOST_TAKEN_MSG, status_code=409)
        # 目标值明文只出现在本响应：库存 sha256，未来核验 worker 比对 TXT 观测值的哈希
        token = secrets.token_urlsafe(32)
        domain = TenantDomain(
            tenant_id=tenant_id,
            host=host,
            verification_hash=sec.token_hash(token),
            verified_at=None,
            enabled=False,
        )
        session.add(domain)
        try:
            session.commit()
        except IntegrityError as exc:
            # 预检到落库之间他者抢先注册同 host：唯一键兜底，固定文案不携带 str(exc)
            session.rollback()
            raise _conflict_from_domain_integrity(exc) from exc
        return {
            **_domain_view(domain),
            "dns_verification_target": f"{DOMAIN_TXT_PREFIX}{token}",
        }


def request_domain_verification(
    tenant_id: str, domain_id: str, *, actor_id: str
) -> dict[str, Any]:
    """创建或复用域版本对应的 Platform Job；真实 DNS 结果只由独立 worker 写入。"""
    with db.session() as session:
        domain = session.execute(
            select(TenantDomain).where(
                TenantDomain.tenant_id == tenant_id, TenantDomain.id == domain_id
            ).with_for_update()
        ).scalar_one_or_none()
        if domain is None:
            raise ServiceError(
                RESOURCE_NOT_FOUND, _DOMAIN_NOT_FOUND_MSG, status_code=404
            )
        if domain.verified_at is not None:
            raise ServiceError(
                STATE_CONFLICT,
                _DOMAIN_ALREADY_VERIFIED_MSG,
                status_code=409,
            )
        run = session.execute(
            select(PlatformJobRun)
            .where(
                PlatformJobRun.kind == _DOMAIN_JOB_KIND,
                PlatformJobRun.resource_type == "domain",
                PlatformJobRun.resource_id == domain.id,
                PlatformJobRun.expected_resource_version == domain.version,
                PlatformJobRun.status.in_(("pending", "running", "retrying")),
            )
            .order_by(PlatformJobRun.created_at.desc(), PlatformJobRun.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if run is None:
            run = PlatformJobRun(
                kind=_DOMAIN_JOB_KIND,
                resource_type="domain",
                resource_id=domain.id,
                initiator_type="platform_member",
                initiator_id=actor_id,
                expected_resource_version=domain.version,
                status="pending",
                processed=0,
                succeeded=0,
                failed=0,
                attempt=0,
                lease_until=None,
                lease_generation=0,
                next_retry_at=None,
                error_code=None,
            )
            session.add(run)
            session.flush()
        session.commit()
        return platform_job_svc.job_view(run)
