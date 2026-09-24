"""支持访问申请/批准/撤销（F03.03 API03）：L6 行锁短事务、自批 403、子集 422、If-Match CAS。

服务层直调覆盖：decision 显式 pending 落库（库层无默认）、P 本人/M pending 两种待办
过滤与租户隔离+游标分页、批准三步同事务（monkeypatch 中途失败与第二连接并发改写
两条路径都断言全回滚/零覆盖）、同一自然人双面自批 403、已决/版本 409、越子集 422
details 逐码（含对象/数组形状错配与嵌套标量）、IntegrityError 固定文案零泄漏、
撤销软删幂等与越租户 404。
路由层覆盖：P platform.support.request 门（发起+自查同域）+ Origin/CSRF、
M support.requests.read 待办门 + support.approve 批准/撤销门、If-Match 缺 428/不符 409、
DTO 白名单精确键、
P/M Cookie audience 互斥、跨租户 404。全部虚构合成数据。
"""

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from sqlalchemy import func, select
from sqlalchemy import text as sql_text

from app import db
from app.core.errors import STATE_CONFLICT
from app.modules.identity import security as sec
from app.modules.identity.models import SupportAccessGrant, SupportAccessRequest
from app.modules.identity.security import hash_password
from app.modules.identity.services import support_access
from app.modules.identity.services.common import ServiceError

_ORIGIN = {"Origin": "http://testserver"}

# OPENAPI-31 SupportAccessRequestView / SupportAccessGrantView：白名单精确键——
# support_user_id/tenant_id/grant_id 与 Grant 的 reason/approved_by/version 不出网
_REQUEST_VIEW_KEYS = {
    "id",
    "reason",
    "requested_actions",
    "requested_resource_scope",
    "decision",
    "decided_by",
    "expires_at",
    "version",
}
_GRANT_VIEW_KEYS = {"id", "allowed_actions", "resource_scope", "expires_at", "revoked_at"}

_PASSWORD = "correct-password-123"


def _error(excinfo) -> ServiceError:
    err = excinfo.value
    assert isinstance(err, ServiceError)
    return err


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _write_headers(csrf: str, **extra: str) -> dict[str, str]:
    return {"Origin": "http://testserver", "X-CSRF-Token": csrf, **extra}


def _request_row(tenant_id: str, request_id: str) -> SupportAccessRequest:
    with db.session() as session:
        row = session.execute(
            select(SupportAccessRequest).where(
                SupportAccessRequest.tenant_id == tenant_id,
                SupportAccessRequest.id == request_id,
            )
        ).scalar_one()
        session.expunge(row)
    return row


def _grant_row(tenant_id: str, grant_id: str) -> SupportAccessGrant:
    with db.session() as session:
        row = session.execute(
            select(SupportAccessGrant).where(
                SupportAccessGrant.tenant_id == tenant_id,
                SupportAccessGrant.id == grant_id,
            )
        ).scalar_one()
        session.expunge(row)
    return row


def _grant_count(tenant_id: str) -> int:
    with db.session() as session:
        return int(
            session.execute(
                select(func.count())
                .select_from(SupportAccessGrant)
                .where(SupportAccessGrant.tenant_id == tenant_id)
            ).scalar_one()
        )


def _request_count(tenant_id: str) -> int:
    with db.session() as session:
        return int(
            session.execute(
                select(func.count())
                .select_from(SupportAccessRequest)
                .where(SupportAccessRequest.tenant_id == tenant_id)
            ).scalar_one()
        )


# ---- 登录夹具：P/M 双面身份按码种入；MFA 密钥随用户创建即绑定（login 直得挑战） ----


def _seed_platform_role(db_engine, role_code: str, permission_codes: tuple[str, ...]) -> str:
    role_id = str(uuid.uuid4())
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "INSERT INTO platform_roles (id, created_at, updated_at, version, code,"
                " name, enabled) VALUES"
                " (UNHEX(REPLACE(:id,'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                " :code, :code, 1)"
            ),
            {"id": role_id, "code": role_code},
        )
        for permission_code in permission_codes:
            conn.execute(
                sql_text(
                    "INSERT INTO platform_role_permissions (id, created_at, updated_at,"
                    " version, role_id, permission_code) VALUES"
                    " (UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                    " UNHEX(REPLACE(:id,'-','')), :code)"
                ),
                {"id": role_id, "code": permission_code},
            )
    return role_id


def _p_login(
    client,
    db_engine,
    make_user,
    make_platform_membership,
    mfa_keyring,
    *,
    codes: tuple[str, ...] = ("platform.support.request",),
    password: str = _PASSWORD,
):
    """种平台成员+角色码并完成 P 登录；返回 (P CSRF, user 行, platform_member_id, TOTP 密钥)。"""
    secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    user = make_user(
        id=user_id,
        password_hash=hash_password(password),
        mfa_secret_ref=mfa_keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
    )
    membership = make_platform_membership(user_id=user_id)
    role_id = _seed_platform_role(db_engine, f"prole-{uuid.uuid4().hex[:8]}", codes)
    with db_engine.begin() as conn:
        # 平台角色挂到成员：platform_permissions 经 platform_member_roles 取有效码
        conn.execute(
            sql_text(
                "INSERT INTO platform_member_roles (id, created_at, updated_at, version,"
                " platform_membership_id, role_id) VALUES"
                " (UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                " UNHEX(REPLACE(:m,'-','')), UNHEX(REPLACE(:r,'-','')))"
            ),
            {"m": membership["id"], "r": role_id},
        )
    challenge = client.post(
        "/api/v1/platform-auth/login",
        json={"email": user["email_normalized"], "password": password},
        headers=_ORIGIN,
    )
    assert challenge.status_code == 202, challenge.text
    verified = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={
            "challenge_id": challenge.json()["data"]["challenge_id"],
            "code": pyotp.TOTP(secret).now(),
        },
        headers=_ORIGIN,
    )
    assert verified.status_code == 200, verified.text
    csrf = client.get("/api/v1/platform-auth/csrf").json()["data"]["token"]
    return csrf, user, membership["id"], secret


def _m_login(
    client,
    db_engine,
    make_tenant,
    make_user,
    mfa_keyring,
    *,
    codes: tuple[str, ...] = ("support.requests.read",),
    tenant=None,
    login_name: str | None = None,
    user=None,
    secret: str | None = None,
    password: str = _PASSWORD,
):
    """种本租户成员+角色码并完成 M 登录；user/secret 复用既有用户（自批同人双面场景）。
    返回 (tenant, M CSRF, member_id, user 行)。"""
    needs_mfa = bool(set(codes) & sec.ADMIN_PERMISSIONS)
    if tenant is None:
        tenant = make_tenant()
    if user is None:
        user_id = str(uuid.uuid4())
        local_secret = pyotp.random_base32() if needs_mfa else None
        user = make_user(
            id=user_id,
            password_hash=hash_password(password),
            mfa_secret_ref=(
                mfa_keyring.encrypt(local_secret, context=f"user-mfa:{user_id}")
                if local_secret
                else None
            ),
        )
        secret = local_secret
    login_name = login_name or f"m{uuid.uuid4().hex[:8]}"
    member_id = str(uuid.uuid4())
    now = user["created_at"]
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,"
                " login_name,display_name,status,authz_version)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,"
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,'Support Approver','active',1)"
            ),
            {
                "tenant": tenant["id"],
                "member": member_id,
                "now": now,
                "user": user["id"],
                "login_name": login_name,
            },
        )
        if codes:
            role_id = str(uuid.uuid4())
            conn.execute(
                sql_text(
                    "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:r,'-','')),:now,:now,1,"
                    " :name,1)"
                ),
                {"t": tenant["id"], "r": role_id, "now": now, "name": f"role-{login_name}"},
            )
            conn.execute(
                sql_text(
                    "INSERT INTO role_permissions"
                    " (tenant_id,id,created_at,updated_at,version,role_id,permission_code)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    " UNHEX(REPLACE(:r,'-','')), :code)"
                ),
                [
                    {
                        "t": tenant["id"],
                        "id": str(uuid.uuid4()),
                        "now": now,
                        "r": role_id,
                        "code": code,
                    }
                    for code in codes
                ],
            )
            conn.execute(
                sql_text(
                    "INSERT INTO member_roles (tenant_id,id,created_at,updated_at,version,"
                    " membership_id,role_id)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:i,'-','')),:now,:now,1,"
                    " UNHEX(REPLACE(:m,'-','')), UNHEX(REPLACE(:r,'-','')))"
                ),
                {
                    "t": tenant["id"],
                    "i": str(uuid.uuid4()),
                    "now": now,
                    "m": member_id,
                    "r": role_id,
                },
            )
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": login_name,
            "password": password,
        },
        headers=_ORIGIN,
    )
    assert login.status_code in (200, 202), login.text
    if login.status_code == 202:
        assert secret is not None, "MFA 挑战需要 TOTP 密钥"
        verified = client.post(
            "/api/v1/auth/mfa/verify",
            json={
                "challenge_id": login.json()["data"]["challenge_id"],
                "code": pyotp.TOTP(secret).now(),
            },
            headers=_ORIGIN,
        )
        assert verified.status_code == 200, verified.text
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    return tenant, csrf, member_id, user


# ---- 服务层：创建/列表（显式 pending、本人/待办过滤、租户隔离、游标） ----


def test_create_request_persists_explicit_pending(
    make_tenant, make_platform_membership, db_engine
):
    tenant = make_tenant()
    member = make_platform_membership()
    expires = _now() + timedelta(hours=2)

    data = support_access.create_request(
        tenant["id"],
        support_user_id=member["id"],
        requested_actions=["members.read", "organizations.read"],
        requested_resource_scope={"connection_ids": ["c1", "c2"]},
        reason="排查租户会话异常-合成",
        expires_at=expires,
    )

    # 响应即 DTO 白名单；decision 由服务层显式落 pending——库层无默认，未批准零支持身份
    assert set(data) == _REQUEST_VIEW_KEYS
    assert data["decision"] == "pending"
    assert data["decided_by"] is None
    assert data["version"] == 1
    assert data["requested_actions"] == ["members.read", "organizations.read"]
    assert data["requested_resource_scope"] == {"connection_ids": ["c1", "c2"]}
    row = _request_row(tenant["id"], data["id"])
    assert (row.decision, row.decided_by, row.grant_id) == ("pending", None, None)
    assert row.support_user_id == member["id"]
    assert row.requested_actions == ["members.read", "organizations.read"]
    assert row.requested_resource_scope == {"connection_ids": ["c1", "c2"]}
    assert row.expires_at == expires


def test_create_request_integrity_error_returns_fixed_message(make_tenant):
    # 被支持者不是平台成员：外键拒绝 → 固定 409 文案，str(exc) 不进 message、零落库
    tenant = make_tenant()
    with pytest.raises(ServiceError) as excinfo:
        support_access.create_request(
            tenant["id"],
            support_user_id=str(uuid.uuid4()),
            requested_actions=["members.read"],
            requested_resource_scope={"connection_ids": []},
            reason="外键拒绝-合成",
            expires_at=_now() + timedelta(hours=1),
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "支持申请数据冲突，请刷新后重试"
    assert _request_count(tenant["id"]) == 0


def test_create_request_unknown_tenant_is_404(make_platform_membership):
    member = make_platform_membership()
    with pytest.raises(ServiceError) as excinfo:
        support_access.create_request(
            str(uuid.uuid4()),
            support_user_id=member["id"],
            requested_actions=["members.read"],
            requested_resource_scope={"connection_ids": []},
            reason="租户不存在-合成",
            expires_at=_now() + timedelta(hours=1),
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("RESOURCE_NOT_FOUND", 404)


def test_list_requests_p_mode_and_m_mode_filters_and_cursor(
    make_tenant, make_platform_membership, make_support_request
):
    tenant = make_tenant()
    mine = make_platform_membership()
    other = make_platform_membership()
    r_pending = make_support_request(
        tenant_id=tenant["id"], support_user_id=mine["id"], decision="pending"
    )
    r_approved = make_support_request(
        tenant_id=tenant["id"], support_user_id=mine["id"], decision="approved"
    )
    r_peer = make_support_request(
        tenant_id=tenant["id"], support_user_id=other["id"], decision="pending"
    )
    foreign = make_tenant()
    make_support_request(tenant_id=foreign["id"], support_user_id=mine["id"])

    # P 本人列表：只回自己提交的（含已决），不因 decision 过滤，不跨租户
    p_rows, _ = support_access.list_requests(
        tenant["id"], support_user_id=mine["id"], decision=None, limit=10, cursor=None
    )
    assert {row["id"] for row in p_rows} == {r_pending["id"], r_approved["id"]}

    # M 待办：本租户 pending——他人申请在列、已决与他租户不在列
    m_rows, _ = support_access.list_requests(
        tenant["id"], support_user_id=None, decision="pending", limit=10, cursor=None
    )
    assert {row["id"] for row in m_rows} == {r_pending["id"], r_peer["id"]}
    assert all(row["decision"] == "pending" for row in m_rows)

    # 游标分页：limit=1 两页不相交并集为全集；非法游标 400（与 G 表口径同文案）
    page1, cursor1 = support_access.list_requests(
        tenant["id"], support_user_id=None, decision="pending", limit=1, cursor=None
    )
    assert len(page1) == 1 and cursor1 is not None
    page2, cursor2 = support_access.list_requests(
        tenant["id"], support_user_id=None, decision="pending", limit=1, cursor=cursor1
    )
    assert len(page2) == 1 and cursor2 is None
    assert {page1[0]["id"], page2[0]["id"]} == {r_pending["id"], r_peer["id"]}
    # P 模式同样分页：锚点带 support_user_id 过滤（本人视图游标不能借他人行推进）
    p_page1, p_cursor1 = support_access.list_requests(
        tenant["id"], support_user_id=mine["id"], decision=None, limit=1, cursor=None
    )
    p_page2, p_cursor2 = support_access.list_requests(
        tenant["id"], support_user_id=mine["id"], decision=None, limit=1, cursor=p_cursor1
    )
    assert {p_page1[0]["id"], p_page2[0]["id"]} == {r_pending["id"], r_approved["id"]}
    assert p_cursor2 is None

    with pytest.raises(ServiceError) as excinfo:
        support_access.list_requests(
            tenant["id"],
            support_user_id=None,
            decision="pending",
            limit=10,
            cursor="not-a-uuid",
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("INVALID_REQUEST", 400)
    # 有效 UUID 但锚点行不存在（或被过滤条件排除）：与格式非法同文案 400
    with pytest.raises(ServiceError) as excinfo:
        support_access.list_requests(
            tenant["id"],
            support_user_id=None,
            decision="pending",
            limit=10,
            cursor=str(uuid.uuid4()),
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("INVALID_REQUEST", 400)


# ---- 服务层：批准（L6 行锁短事务——三步同事务、子集、自批、CAS） ----


def test_approve_request_writes_grant_and_request_in_one_transaction(
    make_tenant, make_platform_membership, make_membership, make_support_request
):
    tenant = make_tenant()
    supported = make_platform_membership()
    approver = make_membership(tenant_id=tenant["id"])
    request = make_support_request(
        tenant_id=tenant["id"],
        support_user_id=supported["id"],
        requested_actions=["members.read", "organizations.read"],
        requested_resource_scope='{"connection_ids": ["c1", "c2"]}',
        reason="申请理由-合成",
    )
    expires = _now() + timedelta(hours=1)

    data = support_access.approve_request(
        tenant["id"],
        request["id"],
        approver["id"],
        expected_version=1,
        allowed_actions=["members.read"],
        resource_scope={"connection_ids": ["c1"]},
        expires_at=expires,
    )

    # Grant DTO 白名单精确键；落库精确断言：被支持者/批准人/继承理由/子集范围/未撤销
    assert set(data) == _GRANT_VIEW_KEYS
    assert data["revoked_at"] is None
    grant = _grant_row(tenant["id"], data["id"])
    assert grant.support_user_id == supported["id"]
    assert grant.approved_by == approver["id"]
    assert grant.reason == "申请理由-合成"
    assert grant.allowed_actions == ["members.read"]
    assert grant.resource_scope == {"connection_ids": ["c1"]}
    assert grant.expires_at == expires
    assert grant.revoked_at is None
    assert grant.version == 1
    # 申请行同事务落 approved + grant 指针 + 决定人 + 版本推进——与 grant 行生共死
    row = _request_row(tenant["id"], request["id"])
    assert row.decision == "approved"
    assert row.grant_id == grant.id
    assert row.decided_by == approver["id"]
    assert row.version == 2


def test_approve_self_approval_same_natural_user_is_403(
    make_tenant, make_platform_membership, make_membership, make_user, make_support_request
):
    # 申请者≠批准人按自然人判定：同一 user 既是 P 申请者又是 M 批准人 → 自我授权，拒绝
    shared = make_user()
    tenant = make_tenant()
    platform_member = make_platform_membership(user_id=shared["id"])
    approver = make_membership(tenant_id=tenant["id"], user_id=shared["id"])
    request = make_support_request(
        tenant_id=tenant["id"], support_user_id=platform_member["id"]
    )

    with pytest.raises(ServiceError) as excinfo:
        support_access.approve_request(
            tenant["id"],
            request["id"],
            approver["id"],
            expected_version=1,
            allowed_actions=["members.read"],
            resource_scope={"connection_ids": []},
            expires_at=_now() + timedelta(hours=1),
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("FORBIDDEN", 403)
    # 零写入：decision 仍 pending、无任何 grant
    row = _request_row(tenant["id"], request["id"])
    assert (row.decision, row.grant_id, row.version) == ("pending", None, 1)
    assert _grant_count(tenant["id"]) == 0


def test_approve_conflicts_on_decided_and_stale_version(
    make_tenant, make_platform_membership, make_membership, make_support_request
):
    tenant = make_tenant()
    approver = make_membership(tenant_id=tenant["id"])

    decided = make_support_request(
        tenant_id=tenant["id"],
        support_user_id=make_platform_membership()["id"],
        decision="approved",
    )
    with pytest.raises(ServiceError) as excinfo:
        support_access.approve_request(
            tenant["id"],
            decided["id"],
            approver["id"],
            expected_version=1,
            allowed_actions=["members.read"],
            resource_scope={"connection_ids": []},
            expires_at=_now() + timedelta(hours=1),
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("STATE_CONFLICT", 409)

    stale = make_support_request(
        tenant_id=tenant["id"], support_user_id=make_platform_membership()["id"]
    )
    with pytest.raises(ServiceError) as excinfo:
        support_access.approve_request(
            tenant["id"],
            stale["id"],
            approver["id"],
            expected_version=9,
            allowed_actions=["members.read"],
            resource_scope={"connection_ids": []},
            expires_at=_now() + timedelta(hours=1),
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("VERSION_CONFLICT", 409)
    assert err.details == [{"field": "version", "reason": "stale"}]
    # 409 零写入：decision 仍 pending、无 grant
    row = _request_row(tenant["id"], stale["id"])
    assert (row.decision, row.grant_id) == ("pending", None)
    assert _grant_count(tenant["id"]) == 0


def test_approve_subset_violations_list_each_offending_code(
    make_tenant, make_platform_membership, make_membership, make_support_request
):
    tenant = make_tenant()
    approver = make_membership(tenant_id=tenant["id"])
    supported = make_platform_membership()
    request = make_support_request(
        tenant_id=tenant["id"],
        support_user_id=supported["id"],
        requested_actions=["members.read"],
        requested_resource_scope='{"connection_ids": ["c1"], "flag": true}',
    )

    def _approve(actions, scope):
        with pytest.raises(ServiceError) as excinfo:
            support_access.approve_request(
                tenant["id"],
                request["id"],
                approver["id"],
                expected_version=1,
                allowed_actions=actions,
                resource_scope=scope,
                expires_at=_now() + timedelta(hours=1),
            )
        return _error(excinfo)

    # 越界动作 + 缺席范围键：details 按契约逐码列出（动作在前、范围随后）
    err = _approve(
        ["members.read", "messages.read"],
        {"connection_ids": ["c1"], "mailbox": "box-1"},
    )
    assert (err.code, err.status_code) == ("VALIDATION_FAILED", 422)
    assert err.details == [
        {"field": "allowed_actions", "reason": "messages.read"},
        {"field": "resource_scope", "reason": "mailbox"},
    ]
    # 范围值超出申请（list 元素不被包含）：报越界元素本身
    err = _approve(["members.read"], {"connection_ids": ["c1", "c2"], "flag": True})
    assert err.details == [{"field": "resource_scope", "reason": "c2"}]
    # 嵌套标量不相等：报叶子越界码
    err = _approve(["members.read"], {"connection_ids": ["c1"], "flag": False})
    assert err.details == [{"field": "resource_scope", "reason": "False"}]
    # 每次 422 都零写入——申请行保持 pending 可继续处理
    row = _request_row(tenant["id"], request["id"])
    assert (row.decision, row.version) == ("pending", 1)
    assert _grant_count(tenant["id"]) == 0

    # 形状错配（申请为数组、批准为对象）同样 422，reason 带越界值码
    list_scope_request = make_support_request(
        tenant_id=tenant["id"],
        support_user_id=supported["id"],
        requested_resource_scope=["all"],
    )
    with pytest.raises(ServiceError) as excinfo:
        support_access.approve_request(
            tenant["id"],
            list_scope_request["id"],
            approver["id"],
            expected_version=1,
            allowed_actions=["members.read"],
            resource_scope={"connection_ids": ["c1"]},
            expires_at=_now() + timedelta(hours=1),
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("VALIDATION_FAILED", 422)
    assert err.details == [
        {"field": "resource_scope", "reason": '{"connection_ids": ["c1"]}'}
    ]

    # 合法子集仍可通过——证明此前 422 未毒化会话/数据
    data = support_access.approve_request(
        tenant["id"],
        request["id"],
        approver["id"],
        expected_version=1,
        allowed_actions=["members.read"],
        resource_scope={"connection_ids": ["c1"], "flag": True},
        expires_at=_now() + timedelta(hours=1),
    )
    assert data["revoked_at"] is None


def test_approve_mid_transaction_failure_rolls_back_grant_and_decision(
    make_tenant, make_platform_membership, make_membership, make_support_request, monkeypatch
):
    # L6：grant INSERT 之后、提交之前任一步失败 → 同事务全回滚，杜绝半批准状态
    tenant = make_tenant()
    approver = make_membership(tenant_id=tenant["id"])
    request = make_support_request(
        tenant_id=tenant["id"],
        support_user_id=make_platform_membership()["id"],
        requested_resource_scope='{"connection_ids": []}',
    )

    def _break_approval(*args, **kwargs):
        raise ServiceError(STATE_CONFLICT, "批准中途失败（注入）", status_code=409)

    monkeypatch.setattr(support_access, "_apply_approval", _break_approval)
    with pytest.raises(ServiceError) as excinfo:
        support_access.approve_request(
            tenant["id"],
            request["id"],
            approver["id"],
            expected_version=1,
            allowed_actions=["members.read"],
            resource_scope={"connection_ids": []},
            expires_at=_now() + timedelta(hours=1),
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("STATE_CONFLICT", 409)
    # 全回滚：已 INSERT 的 grant 行消失、decision 保持 pending、grant_id 仍 NULL
    row = _request_row(tenant["id"], request["id"])
    assert (row.decision, row.grant_id, row.version) == ("pending", None, 1)
    assert _grant_count(tenant["id"]) == 0


def test_approve_sees_concurrent_decision_change_and_overwrites_nothing(
    make_tenant, make_platform_membership, make_membership, make_support_request, db_engine
):
    # 第二连接在批准开锁前改写 decision：批准读到已决状态 → 409，且不覆盖并发结果
    tenant = make_tenant()
    approver = make_membership(tenant_id=tenant["id"])
    request = make_support_request(
        tenant_id=tenant["id"], support_user_id=make_platform_membership()["id"]
    )
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "UPDATE support_access_requests SET decision='rejected', version=version+1"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                " AND id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"t": tenant["id"], "i": request["id"]},
        )
    with pytest.raises(ServiceError) as excinfo:
        support_access.approve_request(
            tenant["id"],
            request["id"],
            approver["id"],
            expected_version=1,
            allowed_actions=["members.read"],
            resource_scope={"connection_ids": []},
            expires_at=_now() + timedelta(hours=1),
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("STATE_CONFLICT", 409)
    row = _request_row(tenant["id"], request["id"])
    assert row.decision == "rejected"  # 并发写入值原样保留，批准零覆盖
    assert row.grant_id is None
    assert _grant_count(tenant["id"]) == 0


def test_approve_sees_concurrent_version_bump(
    make_tenant, make_platform_membership, make_membership, make_support_request, db_engine
):
    # 第二连接在批准前推进版本：行锁读到新版本与 If-Match 不符 → 409 VERSION_CONFLICT
    tenant = make_tenant()
    approver = make_membership(tenant_id=tenant["id"])
    request = make_support_request(
        tenant_id=tenant["id"], support_user_id=make_platform_membership()["id"]
    )
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "UPDATE support_access_requests SET version=99"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                " AND id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"t": tenant["id"], "i": request["id"]},
        )
    with pytest.raises(ServiceError) as excinfo:
        support_access.approve_request(
            tenant["id"],
            request["id"],
            approver["id"],
            expected_version=1,
            allowed_actions=["members.read"],
            resource_scope={"connection_ids": []},
            expires_at=_now() + timedelta(hours=1),
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("VERSION_CONFLICT", 409)
    assert err.details == [{"field": "version", "reason": "stale"}]
    row = _request_row(tenant["id"], request["id"])
    assert (row.decision, row.version) == ("pending", 99)
    assert _grant_count(tenant["id"]) == 0


def test_approve_integrity_error_returns_fixed_message(
    make_tenant, make_platform_membership, make_support_request
):
    # 批准人不是本租户成员：复合 FK 拒绝 → IntegrityError 回固定 409 文案，
    # str(exc) 携带 INSERT 参数（P2 泄漏教训）绝不进 message
    tenant = make_tenant()
    request = make_support_request(
        tenant_id=tenant["id"],
        support_user_id=make_platform_membership()["id"],
        requested_resource_scope='{"connection_ids": []}',
    )
    with pytest.raises(ServiceError) as excinfo:
        support_access.approve_request(
            tenant["id"],
            request["id"],
            str(uuid.uuid4()),
            expected_version=1,
            allowed_actions=["members.read"],
            resource_scope={"connection_ids": []},
            expires_at=_now() + timedelta(hours=1),
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "支持申请数据冲突，请刷新后重试"
    row = _request_row(tenant["id"], request["id"])
    assert (row.decision, row.grant_id) == ("pending", None)
    assert _grant_count(tenant["id"]) == 0


def test_approve_unknown_and_cross_tenant_are_404(
    make_tenant, make_platform_membership, make_membership, make_support_request
):
    tenant = make_tenant()
    foreign = make_tenant()
    approver = make_membership(tenant_id=foreign["id"])
    request = make_support_request(
        tenant_id=tenant["id"], support_user_id=make_platform_membership()["id"]
    )

    with pytest.raises(ServiceError) as excinfo:
        support_access.approve_request(
            foreign["id"],
            request["id"],
            approver["id"],
            expected_version=1,
            allowed_actions=["members.read"],
            resource_scope={"connection_ids": []},
            expires_at=_now() + timedelta(hours=1),
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("RESOURCE_NOT_FOUND", 404)

    with pytest.raises(ServiceError) as excinfo:
        support_access.approve_request(
            foreign["id"],
            str(uuid.uuid4()),
            approver["id"],
            expected_version=1,
            allowed_actions=["members.read"],
            resource_scope={"connection_ids": []},
            expires_at=_now() + timedelta(hours=1),
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("RESOURCE_NOT_FOUND", 404)


# ---- 服务层：撤销（软删 revoked_at 置位、重复幂等、越租户 404） ----


def test_revoke_grant_sets_revoked_at_and_is_idempotent(
    make_tenant, make_platform_membership, make_support_grant
):
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"], support_user_id=make_platform_membership()["id"]
    )

    support_access.revoke_grant(tenant["id"], grant["id"])
    first = _grant_row(tenant["id"], grant["id"])
    assert first.revoked_at is not None  # 软删：行保留，revoked_at 置位即失效

    # 重复撤销幂等：契约 DELETE 无 409 响应位 → 保持首个 revoked_at 不被覆盖
    support_access.revoke_grant(tenant["id"], grant["id"])
    second = _grant_row(tenant["id"], grant["id"])
    assert second.revoked_at == first.revoked_at


def test_revoke_grant_unknown_and_cross_tenant_are_404(make_tenant, make_support_grant):
    tenant = make_tenant()
    foreign = make_tenant()
    grant = make_support_grant(tenant_id=tenant["id"])

    with pytest.raises(ServiceError) as excinfo:
        support_access.revoke_grant(foreign["id"], grant["id"])
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("RESOURCE_NOT_FOUND", 404)
    assert _grant_row(tenant["id"], grant["id"]).revoked_at is None  # 越租户零写入

    with pytest.raises(ServiceError) as excinfo:
        support_access.revoke_grant(tenant["id"], str(uuid.uuid4()))
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("RESOURCE_NOT_FOUND", 404)


# ---- 路由层：P 面申请/查询（platform.support.request 门 + CSRF + DTO 白名单） ----


def test_p_create_and_list_requests_contract(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    mfa_keyring,
):
    p_csrf, _, p_member_id, _ = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    payload = {
        "reason": "P 侧申请理由-合成",
        "requested_actions": ["members.read"],
        "requested_resource_scope": {"connection_ids": ["c1"]},
        "expires_at": "2026-10-01T00:00:00Z",
    }

    created = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json=payload,
        headers=_write_headers(p_csrf),
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert set(data) == _REQUEST_VIEW_KEYS
    assert data["decision"] == "pending"
    assert data["decided_by"] is None
    assert data["version"] == 1
    assert created.headers["ETag"] == '"1"'
    assert created.headers["Location"].endswith(f"/support-access-requests/{data['id']}")
    # support_user_id 由 P 会话推导（服务端推导身份），请求体不携带也不回显
    row = _request_row(tenant["id"], data["id"])
    assert row.support_user_id == p_member_id

    listed = client.get(f"/api/v1/tenants/{tenant['id']}/support-access-requests")
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert set(body) == {"data", "page", "trace_id"}
    assert [item["id"] for item in body["data"]] == [data["id"]]
    assert set(body["data"][0]) == _REQUEST_VIEW_KEYS


def test_p_request_routes_require_support_request_gate_and_csrf(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    mfa_keyring,
):
    # 申请面只认 platform.support.request：持旧租户门码 platform.tenant.update
    # 而无申请码的 P，POST/GET 均 403（租户元数据门盖不住支持申请面）
    tenant = make_tenant()
    payload = {
        "reason": "无权申请-合成",
        "requested_actions": ["members.read"],
        "requested_resource_scope": {"connection_ids": []},
        "expires_at": "2026-10-01T00:00:00Z",
    }
    legacy_csrf, _, _, _ = _p_login(
        client,
        db_engine,
        make_user,
        make_platform_membership,
        mfa_keyring,
        codes=("platform.tenant.update",),
    )
    denied = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json=payload,
        headers=_write_headers(legacy_csrf),
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "FORBIDDEN"
    assert (
        client.get(f"/api/v1/tenants/{tenant['id']}/support-access-requests").status_code
        == 403
    )

    # 读权同样盖不住：仅持 platform.tenant.read 的 P 打申请面 403
    reader_csrf, _, _, _ = _p_login(
        client,
        db_engine,
        make_user,
        make_platform_membership,
        mfa_keyring,
        codes=("platform.tenant.read",),
    )
    denied_read = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json=payload,
        headers=_write_headers(reader_csrf),
    )
    assert denied_read.status_code == 403, denied_read.text

    # 持 platform.support.request 过门、但缺 CSRF：写面 403 且零落库（Origin/CSRF 先于业务写）
    writer_csrf, _, _, _ = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    no_csrf = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json=payload,
        headers=_ORIGIN,
    )
    assert no_csrf.status_code == 403, no_csrf.text
    assert _request_count(tenant["id"]) == 0

    # Origin 不匹配同样 403（same_origin 拒绝跨站提交）
    bad_origin = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json=payload,
        headers={"Origin": "http://evil.example", "X-CSRF-Token": writer_csrf},
    )
    assert bad_origin.status_code == 403, bad_origin.text
    assert _request_count(tenant["id"]) == 0


def test_m_todo_gate_and_pending_filter(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_request,
    mfa_keyring,
):
    # 无 support.requests.read 的成员读不到待办：菜单/其他码不等于授权
    _m_login(client, db_engine, make_tenant, make_user, mfa_keyring, codes=("domains.read",))
    tenant_b = make_tenant()
    denied = client.get("/api/v1/support-access-requests")
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    # 持码成员：本租户 pending 在列，已决与他租户不在列，DTO 白名单精确
    tenant, _, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.requests.read",),
    )
    pending = make_support_request(
        tenant_id=tenant["id"],
        support_user_id=make_platform_membership()["id"],
        requested_resource_scope='{"connection_ids": []}',
    )
    make_support_request(
        tenant_id=tenant["id"],
        support_user_id=make_platform_membership()["id"],
        decision="approved",
    )
    make_support_request(
        tenant_id=tenant_b["id"], support_user_id=make_platform_membership()["id"]
    )
    listed = client.get("/api/v1/support-access-requests")
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert set(body) == {"data", "page", "trace_id"}
    assert [item["id"] for item in body["data"]] == [pending["id"]]
    assert set(body["data"][0]) == _REQUEST_VIEW_KEYS


def test_m_approve_happy_path_end_to_end(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    mfa_keyring,
):
    p_csrf, _, p_member_id, _ = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant, m_csrf, member_id, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve", "support.requests.read"),
    )
    # P 提交申请 → 201 pending
    created = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json={
            "reason": "端到端批准-合成",
            "requested_actions": ["members.read", "organizations.read"],
            "requested_resource_scope": {"connection_ids": ["c1", "c2"]},
            "expires_at": "2026-10-01T00:00:00Z",
        },
        headers=_write_headers(p_csrf),
    )
    assert created.status_code == 201, created.text
    request_id = created.json()["data"]["id"]

    # M 待办可见
    todo = client.get("/api/v1/support-access-requests")
    assert [item["id"] for item in todo.json()["data"]] == [request_id]

    # 批准：If-Match 初始版本 1 → 201 限时 grant（子集收窄）
    approved = client.post(
        f"/api/v1/support-access-requests/{request_id}/approve",
        json={
            "allowed_actions": ["members.read"],
            "resource_scope": {"connection_ids": ["c1"]},
            "expires_at": "2026-10-01T12:00:00Z",
        },
        headers=_write_headers(m_csrf, **{"If-Match": '"1"'}),
    )
    assert approved.status_code == 201, approved.text
    grant_data = approved.json()["data"]
    assert set(grant_data) == _GRANT_VIEW_KEYS
    assert grant_data["revoked_at"] is None
    assert approved.headers["Location"].endswith(
        f"/support-access-grants/{grant_data['id']}"
    )

    # 落库精确断言：grant 三要素 + 申请行 approved/指针/决定人/版本推进
    grant = _grant_row(tenant["id"], grant_data["id"])
    assert grant.support_user_id == p_member_id
    assert grant.approved_by == member_id
    assert grant.reason == "端到端批准-合成"
    assert grant.allowed_actions == ["members.read"]
    assert grant.resource_scope == {"connection_ids": ["c1"]}
    assert grant.revoked_at is None
    row = _request_row(tenant["id"], request_id)
    assert row.decision == "approved"
    assert row.grant_id == grant.id
    assert row.decided_by == member_id
    assert row.version == 2

    # 决定后退出待办；P 本人列表回已决结果与 decided_by
    assert client.get("/api/v1/support-access-requests").json()["data"] == []
    p_list = client.get(f"/api/v1/tenants/{tenant['id']}/support-access-requests")
    items = p_list.json()["data"]
    assert [item["id"] for item in items] == [request_id]
    assert items[0]["decision"] == "approved"
    assert items[0]["decided_by"] == member_id
    assert items[0]["version"] == 2


def test_m_approve_if_match_cas_and_csrf(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_request,
    mfa_keyring,
):
    tenant, m_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve", "support.requests.read"),
    )
    request = make_support_request(
        tenant_id=tenant["id"], support_user_id=make_platform_membership()["id"]
    )
    payload = {
        "allowed_actions": ["members.read"],
        "resource_scope": {"connection_ids": []},
        "expires_at": "2026-10-01T00:00:00Z",
    }
    approve_url = f"/api/v1/support-access-requests/{request['id']}/approve"

    # 写门顺序：CSRF 缺失 403 → If-Match 缺失 428 → 版本不符 409，全程零写入
    no_csrf = client.post(approve_url, json=payload, headers=_ORIGIN)
    assert no_csrf.status_code == 403, no_csrf.text
    missing = client.post(approve_url, json=payload, headers=_write_headers(m_csrf))
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"
    stale = client.post(
        approve_url,
        json=payload,
        headers=_write_headers(m_csrf, **{"If-Match": '"9"'}),
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
    row = _request_row(tenant["id"], request["id"])
    assert (row.decision, row.grant_id, row.version) == ("pending", None, 1)
    assert _grant_count(tenant["id"]) == 0


def test_m_approve_self_approval_route_403_then_peer_approves(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    mfa_keyring,
):
    # 同一自然人持 P 与 M 两面：自己申请、自己批准 → 403（自我授权防线）
    p_csrf, shared_user, p_member_id, secret = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant, m_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve", "support.requests.read"),
        user=shared_user,
        secret=secret,
    )
    created = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json={
            "reason": "自批防线-合成",
            "requested_actions": ["members.read"],
            "requested_resource_scope": {"connection_ids": []},
            "expires_at": "2026-10-01T00:00:00Z",
        },
        headers=_write_headers(p_csrf),
    )
    assert created.status_code == 201, created.text
    request_id = created.json()["data"]["id"]
    assert _request_row(tenant["id"], request_id).support_user_id == p_member_id

    self_approve = client.post(
        f"/api/v1/support-access-requests/{request_id}/approve",
        json={
            "allowed_actions": ["members.read"],
            "resource_scope": {"connection_ids": []},
            "expires_at": "2026-10-01T00:00:00Z",
        },
        headers=_write_headers(m_csrf, **{"If-Match": '"1"'}),
    )
    assert self_approve.status_code == 403, self_approve.text
    assert self_approve.json()["error"]["code"] == "FORBIDDEN"
    row = _request_row(tenant["id"], request_id)
    assert (row.decision, row.version) == ("pending", 1)
    assert _grant_count(tenant["id"]) == 0

    # 对照组：另一自然人的 M 批准员放行——403 是身份防线而非全员拒绝
    _, peer_csrf, peer_id, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve", "support.requests.read"),
        tenant=tenant,
    )
    peer_approve = client.post(
        f"/api/v1/support-access-requests/{request_id}/approve",
        json={
            "allowed_actions": ["members.read"],
            "resource_scope": {"connection_ids": []},
            "expires_at": "2026-10-01T00:00:00Z",
        },
        headers=_write_headers(peer_csrf, **{"If-Match": '"1"'}),
    )
    assert peer_approve.status_code == 201, peer_approve.text
    assert _request_row(tenant["id"], request_id).decided_by == peer_id


def test_m_approve_subset_422_details_and_gate(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    make_support_request,
    mfa_keyring,
):
    tenant, read_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.requests.read",),
    )
    request = make_support_request(
        tenant_id=tenant["id"],
        support_user_id=make_platform_membership()["id"],
        requested_actions=["members.read"],
        requested_resource_scope='{"connection_ids": ["c1"]}',
    )
    payload = {
        "allowed_actions": ["members.read", "messages.read"],
        "resource_scope": {"connection_ids": ["c1"]},
        "expires_at": "2026-10-01T00:00:00Z",
    }
    # 只有待办读码、无 support.approve：批准与撤销都被权限门 403 挡住
    gate_denied = client.post(
        f"/api/v1/support-access-requests/{request['id']}/approve",
        json=payload,
        headers=_write_headers(read_csrf, **{"If-Match": '"1"'}),
    )
    assert gate_denied.status_code == 403, gate_denied.text
    grant = make_support_grant(tenant_id=tenant["id"])
    revoke_denied = client.delete(
        f"/api/v1/support-access-grants/{grant['id']}",
        headers=_write_headers(read_csrf),
    )
    assert revoke_denied.status_code == 403, revoke_denied.text
    assert _grant_row(tenant["id"], grant["id"]).revoked_at is None

    # 持批准码的成员越子集 → 422，details 逐码列越界项，零新增 grant
    #（表内已有上方撤销门自建的 grant，以调用前基线比对而非恒零）
    _, approve_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve",),
        tenant=tenant,
    )
    grants_before = _grant_count(tenant["id"])
    out_of_subset = client.post(
        f"/api/v1/support-access-requests/{request['id']}/approve",
        json=payload,
        headers=_write_headers(approve_csrf, **{"If-Match": '"1"'}),
    )
    assert out_of_subset.status_code == 422, out_of_subset.text
    err = out_of_subset.json()["error"]
    assert err["code"] == "VALIDATION_FAILED"
    assert err["details"] == [
        {"field": "allowed_actions", "reason": "messages.read"}
    ]
    row = _request_row(tenant["id"], request["id"])
    assert (row.decision, row.version) == ("pending", 1)
    assert _grant_count(tenant["id"]) == grants_before


def test_m_revoke_grant_204_idempotent_and_tenant_scoped(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    tenant, m_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve", "support.requests.read"),
    )
    grant = make_support_grant(tenant_id=tenant["id"])
    url = f"/api/v1/support-access-grants/{grant['id']}"

    revoked = client.delete(url, headers=_write_headers(m_csrf))
    assert revoked.status_code == 204, revoked.text
    first = _grant_row(tenant["id"], grant["id"])
    assert first.revoked_at is not None  # 撤销=软删置位，行保留供审计

    # 重复撤销幂等 204，revoked_at 不被覆盖；缺 CSRF 403 且不改状态
    again = client.delete(url, headers=_write_headers(m_csrf))
    assert again.status_code == 204, again.text
    assert _grant_row(tenant["id"], grant["id"]).revoked_at == first.revoked_at
    no_csrf = client.delete(url, headers=_ORIGIN)
    assert no_csrf.status_code == 403, no_csrf.text
    assert _grant_row(tenant["id"], grant["id"]).revoked_at == first.revoked_at

    # 他租户 M 撤销：会话租户收口 → 404，且不改他租户 grant 状态
    #（跨租户请求用第二会话自己的 CSRF——旧 csrf 绑定旧会话，会先撞 403 门）
    other_tenant, other_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve", "support.requests.read"),
    )
    cross = client.delete(url, headers=_write_headers(other_csrf))
    assert cross.status_code == 404, cross.text
    assert _grant_row(tenant["id"], grant["id"]).revoked_at == first.revoked_at
    assert other_tenant["id"] != tenant["id"]


def test_m_approve_cross_tenant_request_is_404(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_request,
    mfa_keyring,
):
    owner_tenant = make_tenant()
    request = make_support_request(
        tenant_id=owner_tenant["id"], support_user_id=make_platform_membership()["id"]
    )
    foreign, foreign_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve", "support.requests.read"),
    )
    denied = client.post(
        f"/api/v1/support-access-requests/{request['id']}/approve",
        json={
            "allowed_actions": ["members.read"],
            "resource_scope": {"connection_ids": []},
            "expires_at": "2026-10-01T00:00:00Z",
        },
        headers=_write_headers(foreign_csrf, **{"If-Match": '"1"'}),
    )
    assert denied.status_code == 404, denied.text
    assert denied.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    row = _request_row(owner_tenant["id"], request["id"])
    assert (row.decision, row.version) == ("pending", 1)
    assert foreign["id"] != owner_tenant["id"]


def test_support_routes_require_matching_audience_cookie(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_request,
    mfa_keyring,
):
    # P/M 双登录并存后互换 Cookie：独立 audience——任一面都拒绝另一面的 Cookie
    p_csrf, _, _, _ = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    p_token = client.cookies.get("wa_platform_session")
    tenant, m_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve", "support.requests.read"),
    )
    m_token = client.cookies.get("wa_session")
    assert p_token and m_token
    request = make_support_request(
        tenant_id=tenant["id"], support_user_id=make_platform_membership()["id"]
    )
    payload = {
        "reason": "audience 互斥-合成",
        "requested_actions": ["members.read"],
        "requested_resource_scope": {"connection_ids": []},
        "expires_at": "2026-10-01T00:00:00Z",
    }
    approve_payload = {
        "allowed_actions": ["members.read"],
        "resource_scope": {"connection_ids": []},
        "expires_at": "2026-10-01T00:00:00Z",
    }

    # 仅 M Cookie 打 P 申请端点 → 401
    client.cookies.clear()
    client.cookies.set("wa_session", m_token)
    p_denied = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json=payload,
        headers=_write_headers(p_csrf),
    )
    assert p_denied.status_code == 401, p_denied.text

    # 仅 P Cookie 打 M 批准端点（写与读）→ 401
    client.cookies.clear()
    client.cookies.set("wa_platform_session", p_token)
    m_denied = client.post(
        f"/api/v1/support-access-requests/{request['id']}/approve",
        json=approve_payload,
        headers=_write_headers(m_csrf, **{"If-Match": '"1"'}),
    )
    assert m_denied.status_code == 401, m_denied.text
    m_list_denied = client.get("/api/v1/support-access-requests")
    assert m_list_denied.status_code == 401, m_list_denied.text
