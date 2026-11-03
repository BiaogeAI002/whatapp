"""Identity request and response DTOs for the tenant M-face and platform P-face APIs."""

import re
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# 机读 format:email 的运行时对齐：依赖树里没有 email-validator（不为 T02 引新包），
# 用保守字面规则——单 @、无空白、域名带点；策略细则（IDN/引号本地段等）归 Task 7 记账
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CaptchaAnswer(StrictRequest):
    id: UUID
    answer: str = Field(min_length=1, max_length=8)


class LoginRequest(StrictRequest):
    tenant_code: str = Field(min_length=1, max_length=32)
    username: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    remember: bool = False
    captcha: CaptchaAnswer | None = Field(
        default=None,
        description="DEC13 candidate only; rejected until that decision is approved",
    )


class PlatformLoginRequest(StrictRequest):
    # format 声明走 json_schema_extra：pydantic v2 不再接受 Field 的 format 关键字
    email: str = Field(
        min_length=3,
        max_length=254,
        json_schema_extra={"format": "email"},
    )
    password: str = Field(min_length=1, max_length=128)
    captcha: CaptchaAnswer | None = Field(
        default=None,
        description="DEC13 candidate only; rejected until that decision is approved",
    )


class MfaVerifyRequest(StrictRequest):
    challenge_id: UUID = Field(
        description="Five-minute, single-use pre-auth capability; not the database row ID."
    )
    code: str = Field(min_length=6, max_length=8)


class MfaStepUpRequest(StrictRequest):
    """MFA 二次验证（OPENAPI-31 MfaStepUpRequest，API01 /auth/mfa/step-up）：
    绑定当前 M 会话，与登录挑战的 challenge_id 无关——验码后只置该会话的
    mfa_verified，不换发新会话、不回 Cookie。"""

    code: str = Field(min_length=6, max_length=8)


class EnrollmentStartRequest(StrictRequest):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "description": (
                "Exactly one short-lived, single-use capability is required; "
                "it is not a database row ID."
            ),
            "oneOf": [
                {"required": ["challenge_id"], "not": {"required": ["enrollment_challenge_id"]}},
                {"required": ["enrollment_challenge_id"], "not": {"required": ["challenge_id"]}},
            ]
        },
    )

    challenge_id: UUID | None = Field(
        default=None,
        description="Reserved re-verification capability; unsupported in T02-P1.",
    )
    enrollment_challenge_id: UUID | None = Field(
        default=None,
        description="Five-minute, single-use enrollment capability; not the database row ID.",
    )

    @model_validator(mode="after")
    def require_exactly_one_challenge(self) -> "EnrollmentStartRequest":
        if bool(self.challenge_id) == bool(self.enrollment_challenge_id):
            raise ValueError("exactly one challenge ID is required")
        return self


class EnrollmentConfirmRequest(StrictRequest):
    code: str = Field(min_length=6, max_length=8)


class PasswordResetRequest(StrictRequest):
    """发起密码重置（OPENAPI-31 PasswordResetRequest）：additionalProperties=false
    由 StrictRequest 承担；恒 202 固定受理体，字段只用于服务端命中查找，
    响应不回显用户存在性与通知结果（防枚举，契约"不返回实际用户/通知结果"）。"""

    tenant_code: str = Field(min_length=1, max_length=32)
    email: str = Field(
        min_length=1,
        max_length=254,
        json_schema_extra={"format": "email"},
    )

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, value: str) -> str:
        # 机读 format:email 的运行时字面校验（与邀请发放同规则，不引 email-validator）
        cleaned = value.strip()
        if len(cleaned) > 254 or not _EMAIL_PATTERN.match(cleaned):
            raise ValueError("email 格式不正确")
        return cleaned


class PasswordResetConfirmRequest(StrictRequest):
    """确认密码重置（OPENAPI-31 PasswordResetConfirmRequest）：token 一次性消费
    （重放 409 / 过期 410 TOKEN_EXPIRED / 未知 404），new_password 按契约 V(128)。"""

    token: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=128)


class SwitchTenantRequest(StrictRequest):
    """切租户（OPENAPI-31 SwitchTenantRequest）：additionalProperties=false 由
    StrictRequest 承担；必须已属于目标租户——未加入/租户不存在统一 403
    固定文案防枚举（计划裁决 3）。"""

    tenant_code: str = Field(min_length=1, max_length=32)


class PasswordResetAccepted(BaseModel):
    """202 固定体（OPENAPI-31 PasswordResetAccepted）：received 恒 true——
    命中与未命中对调用方完全同形，不携带任何存在性/通知信息。"""

    received: Literal[True]


class MemberView(BaseModel):
    id: str
    display_name: str
    organization_id: str | None = None
    status: str
    role_ids: list[str]
    version: int


class OnlineMemberView(BaseModel):
    """在线成员只读视图：不返回 token、session id、user_id、联系方式或 IP。"""

    id: str
    display_name: str
    last_seen_at: str
    session_count: int = Field(ge=1)


class SessionView(BaseModel):
    member: MemberView
    tenant_code: str
    permissions: list[str]
    menus: list[dict[str, object]]
    expires_at: str
    access_mode: str
    authz_version: int


class SessionListItemView(BaseModel):
    """会话列表行（OPENAPI-31 SessionListItem）：四键白名单——token/token_hash
    永不出网（契约「不回 token」），status 受 SM01.session 检查约束三值。"""

    id: str
    status: str
    expires_at: str
    last_seen_at: str


class PlatformSessionView(BaseModel):
    # 契约 §2 白名单：无 tenant_code/membership 身份字段，不回 secret；
    # _session_id 是内部字段，在 API 层 pop 掉不出网
    platform_member_id: str
    display_name: str
    permissions: list[str]
    authz_version: int
    expires_at: str


class ChallengeView(BaseModel):
    challenge_id: str | None = Field(
        default=None,
        description="Five-minute, single-use pre-auth capability; not the database row ID.",
    )
    enrollment_challenge_id: str | None = Field(
        default=None,
        description="Five-minute, single-use enrollment capability; not the database row ID.",
    )
    expires_at: str
    challenge_kind: str


class EnrollmentView(BaseModel):
    enrollment_id: str = Field(
        description="Single-use enrollment capability; not the database row ID."
    )
    otpauth_uri: str
    expires_at: str


class CsrfView(BaseModel):
    token: str


class OrganizationView(BaseModel):
    """组织读写 DTO（OPENAPI-31 OrganizationView）：字段白名单，不含 tenant_id。"""

    id: str
    name: str = Field(max_length=80)
    parent_id: str | None
    kind: Literal["department", "agency"]
    enabled: bool
    version: int = Field(ge=1)


class CreateOrganizationRequest(StrictRequest):
    name: str = Field(min_length=1, max_length=80)
    parent_id: UUID | None = None
    kind: Literal["department", "agency"]


def _non_null_patch_field(schema: dict) -> None:
    """PATCH 的 name/kind 权威定义非 null（OPENAPI-31 PatchOrganizationRequest）：
    运行时仍收 str|Literal 并由 model_validator 拒 null，但 JSON Schema/TS 摘掉 null 分支，
    让编译期就拦下 null，而不是请求发出后才 422；缺省 None=不改，也不进 default 注解。"""
    alternatives = schema.get("anyOf")
    if isinstance(alternatives, list):
        non_null = [alt for alt in alternatives if alt.get("type") != "null"]
        if len(non_null) == 1 and len(alternatives) == 2:
            for key, value in non_null[0].items():
                schema[key] = value
            schema.pop("anyOf")
    schema.pop("default", None)


class PatchOrganizationRequest(StrictRequest):
    """PATCH 白名单（OPENAPI-31 PatchOrganizationRequest）：
    字段缺省=不改；parent_id 显式 null=移回根；name/kind 不接受显式 null。"""

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        json_schema_extra=_non_null_patch_field,
    )
    parent_id: UUID | None = None
    kind: Literal["department", "agency"] | None = Field(
        default=None, json_schema_extra=_non_null_patch_field
    )

    @model_validator(mode="after")
    def reject_null_scalars(self) -> "PatchOrganizationRequest":
        for field in ("name", "kind"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self


class PatchMemberRequest(StrictRequest):
    """PATCH 白名单（OPENAPI-31 PatchMemberRequest 的已批准字段子集）：
    字段缺省=不改；organization_id 显式 null=解绑组织；display_name/status/role_ids
    不接受显式 null（清空角色用空数组）。contact_phone 的加密方案未获批准（DEC 未决），
    本轮不入白名单，提交即按额外字段 422。"""

    display_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        json_schema_extra=_non_null_patch_field,
    )
    organization_id: UUID | None = None
    status: Literal["invited", "active", "disabled", "removed"] | None = Field(
        default=None, json_schema_extra=_non_null_patch_field
    )
    role_ids: list[UUID] | None = Field(default=None, json_schema_extra=_non_null_patch_field)

    @model_validator(mode="after")
    def reject_null_scalars(self) -> "PatchMemberRequest":
        for field in ("display_name", "status", "role_ids"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self


class JobResourceView(BaseModel):
    """Job 资源引用（OPENAPI-31 Job.resource）：url 指向真实可读路由。"""

    type: str
    id: str
    url: str | None = None


class JobView(BaseModel):
    """202/读取作业视图（OPENAPI-31 Job）：id 始终 job_id，status_url 指向 /api/v1/jobs/{id}。"""

    id: str
    kind: str = Field(max_length=80)
    status: Literal["pending", "running", "retrying", "succeeded", "failed", "cancelled"]
    processed: int = Field(ge=0)
    succeeded: int = Field(ge=0)
    failed: int = Field(ge=0)
    resource: JobResourceView
    result_resource: JobResourceView | None = None
    error_code: str | None = None
    created_at: str
    status_url: str
    version: int = Field(ge=1)
    retry_of_job_id: str | None = None
    cancel_requested_at: str | None = None


class InvitationView(BaseModel):
    """邀请脱敏详情（契约补口 GET /members/invitations/{id}）：
    只回掩码邮箱与元数据，不含令牌明文/token_hash/邮箱全址。"""

    id: str
    email_masked: str
    login_name: str = Field(max_length=80)
    organization_id: str | None = None
    role_ids: list[str]
    expires_at: str
    consumed_at: str | None = None
    version: int = Field(ge=1)


class CreateMemberInvitationRequest(StrictRequest):
    """发放邀请（OPENAPI-31 CreateMemberInvitationRequest）：
    role_ids 在服务层插入前做同租户校验；email 运行时按 format:email 字面校验。"""

    email: str = Field(max_length=254, json_schema_extra={"format": "email"})
    login_name: str = Field(max_length=80)
    organization_id: UUID | None = None
    role_ids: list[UUID]

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) > 254 or not _EMAIL_PATTERN.match(cleaned):
            raise ValueError("email 格式不正确")
        return cleaned


class AcceptInvitationRequest(StrictRequest):
    """新身份须携 new_password 设密（缺失422 VALIDATION_FAILED）；
    已存在 user 必须携 current_password 完成本人归属证明（缺失/错误401
    INVALID_CREDENTIALS），携 new_password 一律422拒改密——邀请绝不覆盖全局密码；
    原子消费并绑定仍有效角色，重放409、过期410 TOKEN_EXPIRED、未知令牌404。"""

    invitation_token: str = Field(max_length=256)
    login_name: str | None = Field(default=None, max_length=80)
    new_password: str | None = Field(default=None, max_length=128)
    current_password: str | None = Field(default=None, max_length=128)


class InvitationIssueEnvelope(BaseModel):
    """发放邀请的 202 信封：Job 之外单携一次性 invitation_token——
    明文只在本响应出现一次，库存 sha256，任何读取面不再回显。"""

    data: JobView
    invitation_token: str
    trace_id: str


# 角色权限码：OPENAPI-31 items maxLength=100，逐项约束在运行时生效
PermissionCode = Annotated[str, Field(max_length=100)]


class RoleView(BaseModel):
    """角色读写 DTO（OPENAPI-31 RoleView）：permission_codes 是授权天花板作用面。"""

    id: str
    name: str = Field(max_length=80)
    permission_codes: list[PermissionCode]
    enabled: bool
    version: int = Field(ge=1)


class CreateRoleRequest(StrictRequest):
    """创建角色（OPENAPI-31 CreateRoleRequest）：permission_codes 缺省不给默认值，
    由服务层做授权天花板校验后整包落库。"""

    name: str = Field(min_length=1, max_length=80)
    permission_codes: list[PermissionCode]
    enabled: bool = True


class PatchRoleRequest(StrictRequest):
    """PATCH 白名单（OPENAPI-31 PatchRoleRequest）：字段缺省=不改；
    name/permission_codes/enabled 不接受显式 null（清空权限用空数组）。"""

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        json_schema_extra=_non_null_patch_field,
    )
    permission_codes: list[PermissionCode] | None = Field(
        default=None, json_schema_extra=_non_null_patch_field
    )
    enabled: bool | None = Field(default=None, json_schema_extra=_non_null_patch_field)

    @model_validator(mode="after")
    def reject_null_scalars(self) -> "PatchRoleRequest":
        for field in ("name", "permission_codes", "enabled"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self


class PermissionView(BaseModel):
    """权限字典条目（OPENAPI-31 PermissionView）：只回当前会话有效权限集命中项。"""

    code: str = Field(max_length=100)
    description: str = Field(max_length=255)


class MenuView(BaseModel):
    """菜单字典条目（OPENAPI-31 MenuView）：菜单不替代授权，仅回可见菜单。"""

    code: str = Field(max_length=80)
    parent_code: str | None = None
    route_name: str = Field(max_length=100)
    # 契约把 permission_code 列入 required 但允许 null：无权限要求的根菜单即 null
    permission_code: str | None
    sort: int


class ResourceGrantView(BaseModel):
    """脱敏授权视图（OPENAPI-31）：服务端强制同租户校验，不含 tenant_id。"""

    id: str
    subject_type: Literal["member", "organization"]
    subject_id: str
    resource_type: str = Field(max_length=40)
    resource_id: str
    actions: list[str]
    expires_at: str | None = None
    version: int = Field(ge=1)


class CreateResourceGrantRequest(StrictRequest):
    """创建资源授权（OPENAPI-31 CreateResourceGrantRequest）：
    subject_type 受 Literal 枚举约束（非法值 422），同租户校验在服务层 O9 补偿。"""

    subject_type: Literal["member", "organization"]
    subject_id: UUID
    resource_type: str = Field(max_length=40)
    resource_id: UUID
    actions: list[str]
    expires_at: datetime | None = None


# ---- P 面租户与域名 DTO（API02；响应字段以 OPENAPI-31 为权威）----


class TenantView(BaseModel):
    """租户读 DTO（OPENAPI-31 Tenant）：仅 P 管理面回显；不含 plan_id/admin_email——
    二者是写入侧契约字段，而 DATA-MODEL-SPEC 的 tenants 无对应列（套餐域 T11 未建
    DEC09、初始管理员开通语义未定义），存储与开通语义拟建。"""

    id: str
    code: str = Field(max_length=32)
    name: str = Field(max_length=80)
    description: str | None = Field(default=None, max_length=500)
    status: Literal["active", "suspended", "expired", "archived"]
    timezone: str = Field(max_length=64)
    expires_at: str | None = None
    version: int = Field(ge=1)


def _validate_iana_timezone(value: str) -> str:
    """IANA 时区名校验（DATA-MODEL-SPEC tenants.timezone 服务端校验）：
    非空且系统 tzdata 可解析，否则 422——不把无效时区落库留给到期批处理炸。"""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("timezone 不能为空")
    try:
        ZoneInfo(cleaned)
    except (ValueError, KeyError) as exc:  # ZoneInfoNotFoundError 是 KeyError 子类
        raise ValueError("timezone 不是有效的 IANA 时区名") from exc
    return cleaned


class CreateTenantRequest(StrictRequest):
    """创建租户（OPENAPI-31 CreateTenantRequest）：plan_id/admin_email 契约必填——
    plan_id 只校验 UUID 形状、不校验套餐存在性（T11 未建，DEC09）；admin_email 按
    format:email 字面校验，初始管理员开通语义契约未定义（服务层零部分成员写入）。"""

    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=80)
    timezone: str = Field(min_length=1, max_length=64)
    plan_id: UUID
    admin_email: str = Field(max_length=254, json_schema_extra={"format": "email"})
    expires_at: datetime | None = None

    @field_validator("admin_email")
    @classmethod
    def validate_admin_email(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) > 254 or not _EMAIL_PATTERN.match(cleaned):
            raise ValueError("admin_email 格式不正确")
        return cleaned

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        return _validate_iana_timezone(value)


class PatchTenantRequest(StrictRequest):
    """PATCH 白名单（OPENAPI-31 PatchTenantRequest = §API02 五字段 + §2 补充字段
    Tenant.description）：缺省=不改；name/description/timezone/status/plan_id 拒绝
    显式 null；expires_at 显式 null=清除到期；plan_id 只透传不落库（tenants 无列，
    DEC09/T11 拟建）。"""

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        json_schema_extra=_non_null_patch_field,
    )
    description: str | None = Field(
        default=None, max_length=500, json_schema_extra=_non_null_patch_field
    )
    timezone: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        json_schema_extra=_non_null_patch_field,
    )
    expires_at: datetime | None = None
    status: Literal["active", "suspended", "expired", "archived"] | None = Field(
        default=None, json_schema_extra=_non_null_patch_field
    )
    plan_id: UUID | None = Field(
        default=None, json_schema_extra=_non_null_patch_field
    )

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        # 显式 null 由 model_validator 统一按 must-not-be-null 拒绝，这里只校验真值
        if value is None:
            return value
        return _validate_iana_timezone(value)

    @model_validator(mode="after")
    def reject_null_scalars(self) -> "PatchTenantRequest":
        for field in ("name", "description", "timezone", "status", "plan_id"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self


class DomainView(BaseModel):
    """域名读 DTO（OPENAPI-31 DomainView）：M/P 两面同 DTO，脱敏——无
    tenant_id/verification_hash；M 不能自行设置 verified_at（API02）。"""

    id: str
    host: str = Field(max_length=253)
    verified_at: str | None = None
    enabled: bool
    version: int = Field(ge=1)


class DomainCreateView(BaseModel):
    """域名创建响应（OPENAPI-31 DomainCreateView）：附 DNS TXT 目标值（明文只此一次）；
    所有权验证通过前 enabled=false、verified_at=null——本轮不发起任何网络探测。"""

    id: str
    host: str = Field(max_length=253)
    verified_at: str | None = None
    enabled: bool
    version: int = Field(ge=1)
    dns_verification_target: str = Field(max_length=255)


_HOST_LABEL_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")


class CreateDomainRequest(StrictRequest):
    """创建域名验证意图（OPENAPI-31 CreateDomainRequest）：host 去空白转小写、
    禁通配（DATA-MODEL O3）、逐标签 DNS 合法性校验；纯字面校验，绝不请求该 host/URL。"""

    host: str = Field(min_length=1, max_length=253)

    @field_validator("host")
    @classmethod
    def validate_host(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("host 不能为空")
        if len(cleaned) > 253:
            raise ValueError("host 不能超过 253 个字符")
        if "*" in cleaned:
            raise ValueError("host 不允许通配符")
        labels = cleaned.split(".")
        if any(not label or len(label) > 63 for label in labels):
            raise ValueError("host 格式不正确")
        if any(not _HOST_LABEL_PATTERN.match(label) for label in labels):
            raise ValueError("host 格式不正确")
        return cleaned


class SupportAccessRequestView(BaseModel):
    """支持申请读 DTO（OPENAPI-31 SupportAccessRequestView）：白名单不含
    support_user_id/tenant_id/grant_id——申请者身份由会话推导不出网，grant 指针
    只在批准后经 Grant 面读取；scope 为对象（契约 requested_resource_scope object）。"""

    id: str
    reason: str = Field(max_length=500)
    requested_actions: list[str]
    requested_resource_scope: dict[str, Any]
    decision: Literal["pending", "approved", "rejected"]
    decided_by: str | None = None
    expires_at: str
    version: int = Field(ge=1)


class SupportAccessGrantView(BaseModel):
    """限时授权读 DTO（OPENAPI-31 SupportAccessGrantView）：白名单不含
    reason/approved_by/version/support_user_id——批准人审计走申请行 decided_by，
    撤销状态只回 revoked_at 时间戳（NULL=仍有效）。"""

    id: str
    allowed_actions: list[str]
    resource_scope: dict[str, Any]
    expires_at: str
    revoked_at: str | None = None


class SupportSessionView(BaseModel):
    """S 会话读 DTO（OPENAPI-31 SupportSessionView）：白名单六字段——
    不返回被支持成员身份凭据，也不出网 tenant_id/platform_session_id/token_hash
    与 grant 的 reason/approved_by 等内部列。"""

    support_session_id: str
    grant_id: str
    tenant_code: str
    allowed_actions: list[str]
    resource_scope: dict[str, Any]
    expires_at: str


class SupportMemberView(BaseModel):
    """S 面成员只读 DTO：契约 §2 Member 白名单的 S 投影——比 M 面少 version
    （S 是纯只读身份，没有 If-Match/CAS 场景），联系方式类扩展字段不经此模型。"""

    id: str
    display_name: str
    organization_id: str | None = None
    status: str
    role_ids: list[str]


class SupportOrganizationView(BaseModel):
    """S 面组织只读 DTO：§2 OrganizationView 的 S 投影——无 version（S 无写面）。"""

    id: str
    name: str = Field(max_length=80)
    parent_id: str | None
    kind: Literal["department", "agency"]
    enabled: bool


class CreateSupportSessionRequest(StrictRequest):
    """P 换 S 会话（OPENAPI-31）：additionalProperties=false 由 StrictRequest 承担；
    只带 grant_id——租户取自路径、P 身份取自会话，支持范围以 grant 为准。"""

    grant_id: UUID


class CreateSupportAccessRequest(StrictRequest):
    """P 提交支持申请（OPENAPI-31）：additionalProperties=false 由 StrictRequest 承担；
    不携带 support_user_id——身份由 P 会话服务端推导（§1 身份规则）。"""

    reason: str = Field(min_length=1, max_length=500)
    requested_actions: list[str]
    requested_resource_scope: dict[str, Any]
    expires_at: datetime


class ApproveSupportAccessRequest(StrictRequest):
    """M 批准支持申请（OPENAPI-31）：批准范围必须是申请子集；If-Match 与
    申请者不能自批在路由/服务层执行，DTO 只承担字段形状（description 同契约）。"""

    allowed_actions: list[str]
    resource_scope: dict[str, Any]
    expires_at: datetime
