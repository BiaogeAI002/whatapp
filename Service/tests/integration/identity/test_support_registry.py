"""S 只读白名单注册表（F03.03 API03）：显式登记默认拒绝、resource_scope 圈定与脱敏投影。

路由层：注册表命中（members.read/organizations.read）→ 200，响应精确断言 + 落库行
回读对照；resource_scope 按对象形状圈定（member_ids 点名优先、organization_ids 圈
组织），范围外成员/组织不出现，认不出的形状 fail-closed 空列表。注册表层：路由仍
挂载但条目被撤 → 403（默认拒绝的注册表腿）；路由层：未挂载路径 → 404。会话层：
grant.allowed_actions 不含目标动作 → 403（同 grant 另一动作 200 对照）。只读保证：
S POST 读路径 → 405、S Cookie 打业务写端点 → 401；M/P Cookie 打 S 端点 → 401
（三 audience 互斥）。服务层：redacted 开关真用例——version 在 M 面投影存在、
S 面缺席，联系方式类字段任何一面都不出网；scope 形状（对象/数组/标量/None）与
跨游标页过滤分支全覆盖。全部虚构合成数据。
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pyotp
from sqlalchemy import func, select
from sqlalchemy import text as sql_text

from app import db
from app.modules.identity.models import Membership, Organization
from app.modules.identity.security import hash_password
from app.modules.identity.services import members as mem_svc
from app.modules.identity.services import organizations as org_svc
from app.modules.identity.services import support_registry

_ORIGIN = {"Origin": "http://testserver"}
_S_COOKIE = "wa_support_session"
_PASSWORD = "correct-password-123"
# 双层默认拒绝文案钉死：注册表腿与会话腿同为 403 FORBIDDEN，
# 不同文案区分拒因，用例才能证明两层各自独立生效
_REGISTRY_MISS_MSG = "只读能力未开放"
_ACTION_MISS_MSG = "当前授权范围不含该操作"
# S 面脱敏投影键集：契约 §2 白名单去掉写侧 version（S 无写面、无 If-Match 用途）
_S_MEMBER_KEYS = {"id", "display_name", "organization_id", "status", "role_ids"}
_S_ORG_KEYS = {"id", "name", "parent_id", "kind", "enabled"}
# 联系方式/凭据类字段：M 面 S 面都不允许出网（DEC 落地后的 contact_phone_masked 同理）
_SENSITIVE_KEYS = (
    "contact_phone",
    "contact_phone_masked",
    "contact_phone_ciphertext",
    "login_name",
    "email",
    "user_id",
    "tenant_id",
    "authz_version",
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _write_headers(csrf: str, **extra: str) -> dict[str, str]:
    return {"Origin": "http://testserver", "X-CSRF-Token": csrf, **extra}


# ---- 登录/换会话夹具：与 test_support_sessions 同口径（P 按码种入、M 直登） ----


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
):
    """种平台成员+角色码并完成 P 登录；返回 (P CSRF, platform_member_id)。"""
    secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    user = make_user(
        id=user_id,
        password_hash=hash_password(_PASSWORD),
        mfa_secret_ref=mfa_keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
    )
    membership = make_platform_membership(user_id=user_id)
    role_id = _seed_platform_role(db_engine, f"prole-{uuid.uuid4().hex[:8]}", codes)
    with db_engine.begin() as conn:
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
        json={"email": user["email_normalized"], "password": _PASSWORD},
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
    return csrf, membership["id"]


def _m_login(client, db_engine, make_tenant, make_user) -> str:
    """非管理员 M 直登（无角色码）：给 audience 互斥用例一枚合法 wa_session。"""
    tenant = make_tenant()
    user = make_user(password_hash=hash_password(_PASSWORD))
    login_name = f"m{uuid.uuid4().hex[:8]}"
    member_id = str(uuid.uuid4())
    now = user["created_at"]
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,"
                " login_name,display_name,status,authz_version)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,"
                ":now,1,UNHEX(REPLACE(:user,'-','')), :login_name,'Support Face','active',1)"
            ),
            {
                "tenant": tenant["id"],
                "member": member_id,
                "now": now,
                "user": user["id"],
                "login_name": login_name,
            },
        )
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": login_name,
            "password": _PASSWORD,
        },
        headers=_ORIGIN,
    )
    assert login.status_code == 200, login.text
    token = client.cookies.get("wa_session")
    assert token
    return token


def _issue(client, tenant_id: str, grant_id: str, csrf: str):
    """P 换发 S 会话：201 后独立 wa_support_session Cookie 即后续 S 面凭据。"""
    resp = client.post(
        f"/api/v1/tenants/{tenant_id}/support-sessions",
        json={"grant_id": grant_id},
        headers=_write_headers(csrf),
    )
    assert resp.status_code == 201, resp.text
    assert client.cookies.get(_S_COOKIE)
    return resp


# ---- 路由层：注册表命中 happy path——scope 过滤生效 + 脱敏键集 + 落库回读 ----


def test_registry_read_members_and_organizations_scope_and_redaction(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_organization,
    make_membership,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    org_in = make_organization(tenant_id=tenant["id"], name="范围内组织")
    org_out = make_organization(
        tenant_id=tenant["id"], parent_id=org_in["id"], name="范围外组织"
    )
    member_in = make_membership(
        tenant_id=tenant["id"],
        organization_id=org_in["id"],
        display_name="范围内成员",
        contact_phone_ciphertext="cipher-合成-13800000000",
    )
    member_out = make_membership(
        tenant_id=tenant["id"], organization_id=org_out["id"], display_name="范围外成员"
    )
    member_no_org = make_membership(
        tenant_id=tenant["id"], organization_id=None, display_name="无组织成员"
    )
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        # 指定已有成员当批准人：工厂缺省会自建成员，污染落库计数断言
        approved_by=member_no_org["id"],
        allowed_actions=["members.read", "organizations.read"],
        resource_scope=json.dumps({"organization_ids": [org_in["id"]]}),
        expires_at=_now() + timedelta(hours=8),
    )
    _issue(client, tenant["id"], grant["id"], p_csrf)

    members_resp = client.get("/api/v1/support/members")
    assert members_resp.status_code == 200, members_resp.text
    body = members_resp.json()
    assert set(body) == {"data", "page", "trace_id"}
    assert body["page"] == {"limit": 20, "next_cursor": None}
    # resource_scope 过滤生效：只有圈定组织内的成员出现，范围外/无组织成员不出现
    assert [row["id"] for row in body["data"]] == [member_in["id"]]
    # 脱敏投影键集精确断言：S 面无 version，联系方式/凭据类字段一律缺席
    row = body["data"][0]
    assert set(row) == _S_MEMBER_KEYS
    assert row["display_name"] == "范围内成员"
    assert row["organization_id"] == org_in["id"]
    assert row["status"] == "invited"
    assert row["role_ids"] == []
    for key in _SENSITIVE_KEYS:
        assert key not in row
    # 落库回读对照：响应行确实来自库中行，库内另有两行被范围挡在外面
    with db.session() as session:
        stored = {
            m.id: m
            for m in session.execute(
                select(Membership).where(Membership.tenant_id == tenant["id"])
            )
            .scalars()
            .all()
        }
    assert set(stored) == {member_in["id"], member_out["id"], member_no_org["id"]}
    assert stored[member_in["id"]].display_name == "范围内成员"
    assert stored[member_in["id"]].contact_phone_ciphertext == "cipher-合成-13800000000"

    orgs_resp = client.get("/api/v1/support/organizations")
    assert orgs_resp.status_code == 200, orgs_resp.text
    orgs_body = orgs_resp.json()
    assert set(orgs_body) == {"data", "page", "trace_id"}
    # 组织面同 scope：只回圈定 id 本身，不级联子组织
    assert [item["id"] for item in orgs_body["data"]] == [org_in["id"]]
    org_row = orgs_body["data"][0]
    assert set(org_row) == _S_ORG_KEYS
    assert org_row["name"] == "范围内组织"
    assert org_row["enabled"] is True
    for key in _SENSITIVE_KEYS + ("version", "parent_key", "root_key"):
        assert key not in org_row


def test_registry_read_member_ids_scope_takes_precedence(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_organization,
    make_membership,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="点名对照组织")
    named = make_membership(
        tenant_id=tenant["id"], organization_id=None, display_name="被点名成员"
    )
    org_member = make_membership(
        tenant_id=tenant["id"], organization_id=org["id"], display_name="组织内成员"
    )
    # member_ids 点名优先于 organization_ids：即便组织圈了别的成员，也只回点名行
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        approved_by=org_member["id"],
        allowed_actions=["members.read"],
        resource_scope=json.dumps(
            {"member_ids": [named["id"]], "organization_ids": [org["id"]]}
        ),
        expires_at=_now() + timedelta(hours=8),
    )
    _issue(client, tenant["id"], grant["id"], p_csrf)

    resp = client.get("/api/v1/support/members")
    assert resp.status_code == 200, resp.text
    assert [row["id"] for row in resp.json()["data"]] == [named["id"]]
    assert org_member["id"] not in {row["id"] for row in resp.json()["data"]}


def test_registry_read_fail_closed_when_scope_names_nothing(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_membership,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    make_membership(tenant_id=tenant["id"], display_name="未入范围成员")
    # 范围只圈了连接（与成员维度无关）：成员面默认拒绝为空列表，不是放行全租户
    only_member = make_membership(tenant_id=tenant["id"], display_name="未入范围成员2")
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        approved_by=only_member["id"],
        allowed_actions=["members.read"],
        resource_scope=json.dumps({"connection_ids": ["c1"]}),
        expires_at=_now() + timedelta(hours=8),
    )
    _issue(client, tenant["id"], grant["id"], p_csrf)

    resp = client.get("/api/v1/support/members")
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == []
    with db.session() as session:
        total = session.execute(
            select(func.count())
            .select_from(Membership)
            .where(Membership.tenant_id == tenant["id"])
        ).scalar_one()
    # 库里有行（两行都在范围外）、响应为空——空列表来自范围过滤而非没数据
    assert total == 2


# ---- 注册表层 403 vs 路由层 404：默认拒绝的两条腿各用例钉死 ----


def test_unregistered_action_denied_at_registry_layer(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_organization,
    make_support_grant,
    mfa_keyring,
    monkeypatch,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="注册表撤条目组织")
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        allowed_actions=["members.read"],
        resource_scope=json.dumps({"organization_ids": [org["id"]]}),
        expires_at=_now() + timedelta(hours=8),
    )
    _issue(client, tenant["id"], grant["id"], p_csrf)

    # 模拟能力被从注册表撤下：路由仍挂载（不落 404），注册表查不到即 403——
    # 证明放行依据是注册表而非"路由存在"
    monkeypatch.delitem(support_registry.SUPPORT_ROUTE_REGISTRY, "members.read")
    resp = client.get("/api/v1/support/members")
    assert resp.status_code == 403, resp.text
    error = resp.json()["error"]
    assert error["code"] == "FORBIDDEN"
    assert error["message"] == _REGISTRY_MISS_MSG


def test_unmounted_path_denied_at_route_layer(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_organization,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="未挂载路径对照组织")
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        allowed_actions=["members.read"],
        resource_scope=json.dumps({"organization_ids": [org["id"]]}),
        expires_at=_now() + timedelta(hours=8),
    )
    _issue(client, tenant["id"], grant["id"], p_csrf)

    # 未登记也未挂载的读路径：路由层直接 404，根本到不了注册表判定
    resp = client.get("/api/v1/support/messages")
    assert resp.status_code == 404, resp.text
    assert resp.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_registry_closed_mapping_matches_mounted_support_reads(client):
    """注册表闭合性：/support/* 挂载读路由与 SUPPORT_ROUTE_REGISTRY 双向一致且只读。"""
    # 走运行时 OpenAPI 枚举已挂载面（include_router 在本 FastAPI 版本是嵌套路由，
    # 顶层 routes 看不到 APIRoute；openapi paths 是挂载结果的稳定投影）
    verbs = {"get", "post", "patch", "put", "delete"}
    mounted = {
        (path.removeprefix("/api/v1"), method.upper())
        for path, operations in client.app.openapi()["paths"].items()
        if path.startswith("/api/v1/support/")
        for method in operations
        if method in verbs
    }
    registered = {
        (entry.path, entry.method) for entry in support_registry.SUPPORT_ROUTE_REGISTRY.values()
    }
    assert mounted == registered
    assert registered  # 首批两条（members.read/organizations.read）都在
    assert all(
        entry.method == "GET" for entry in support_registry.SUPPORT_ROUTE_REGISTRY.values()
    )
    assert {"members.read", "organizations.read"} <= set(
        support_registry.SUPPORT_ROUTE_REGISTRY
    )


# ---- 会话层：grant.allowed_actions 不含目标动作 → 403（同 grant 对照面 200） ----


def test_action_missing_from_session_allowed_actions_denied(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_organization,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="动作对照组织")
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        allowed_actions=["organizations.read"],
        resource_scope=json.dumps({"organization_ids": [org["id"]]}),
        expires_at=_now() + timedelta(hours=8),
    )
    _issue(client, tenant["id"], grant["id"], p_csrf)

    denied = client.get("/api/v1/support/members")
    assert denied.status_code == 403, denied.text
    error = denied.json()["error"]
    assert error["code"] == "FORBIDDEN"
    assert error["message"] == _ACTION_MISS_MSG
    # 对照面：注册表已登记且 grant 批了 organizations.read → 正常 200
    allowed = client.get("/api/v1/support/organizations")
    assert allowed.status_code == 200, allowed.text
    assert [item["id"] for item in allowed.json()["data"]] == [org["id"]]


# ---- 只读保证：S POST 读路径 405；S Cookie 打业务写端点 401 ----


def test_s_write_attempts_are_rejected(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_organization,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="写拒绝对照组织")
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        allowed_actions=["members.read", "organizations.read"],
        resource_scope=json.dumps({"organization_ids": [org["id"]]}),
        expires_at=_now() + timedelta(hours=8),
    )
    _issue(client, tenant["id"], grant["id"], p_csrf)

    # 注册表读路径只挂 GET：S 携带自身会话 POST 也是 405，方法层挡住写语义
    read_post = client.post("/api/v1/support/members", json={})
    assert read_post.status_code == 405, read_post.text
    assert read_post.json()["error"]["code"] == "METHOD_NOT_ALLOWED"

    # 业务写端点认 M Cookie：S Cookie 换不出 M 会话 → 401，S 无法经自身凭据写业务
    write = client.post(
        "/api/v1/organizations",
        json={"name": "S不该建的组织", "kind": "department"},
        headers=_write_headers("irrelevant-csrf"),
    )
    assert write.status_code == 401, write.text
    assert write.json()["error"]["code"] == "AUTH_REQUIRED"
    with db.session() as session:
        count = session.execute(
            select(func.count())
            .select_from(Organization)
            .where(Organization.tenant_id == tenant["id"])
        ).scalar_one()
    assert count == 1  # 只有种子组织，零写入


# ---- audience 互斥：M/P Cookie 打 S 端点一律 401 ----


def test_m_and_p_cookies_rejected_on_s_read_endpoint(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    mfa_keyring,
):
    # P：真实有效平台会话在手，S 端点也只认独立 wa_support_session → 401
    _p_login(client, db_engine, make_user, make_platform_membership, mfa_keyring)
    assert client.cookies.get("wa_platform_session")
    p_attempt = client.get("/api/v1/support/members")
    assert p_attempt.status_code == 401, p_attempt.text
    assert p_attempt.json()["error"]["code"] == "AUTH_REQUIRED"

    # M：真实有效租户会话同理 → 401（三 Cookie 名不同、互不识别）
    client.cookies.clear()
    _m_login(client, db_engine, make_tenant, make_user)
    assert client.cookies.get("wa_session")
    m_attempt = client.get("/api/v1/support/members")
    assert m_attempt.status_code == 401, m_attempt.text
    assert m_attempt.json()["error"]["code"] == "AUTH_REQUIRED"


# ---- 服务层：redacted 开关行为断言 + scope 形状分支 ----


def test_redacted_projection_drops_version_and_never_emits_sensitive_fields(
    make_tenant, make_organization, make_membership
):
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="投影对照组织")
    make_membership(
        tenant_id=tenant["id"],
        organization_id=org["id"],
        display_name="投影对照成员",
        contact_phone_ciphertext="cipher-合成-13900000000",
    )

    full_members, _ = mem_svc.list_members(tenant["id"], limit=20, cursor=None)
    red_members, _ = mem_svc.list_members(
        tenant["id"], limit=20, cursor=None, redacted=True
    )
    # 参数必须有行为：S 投影恰比 M 投影少 version 一个键，其余同构
    assert "version" in full_members[0]
    assert "version" not in red_members[0]
    assert set(red_members[0]) == set(full_members[0]) - {"version"}
    assert set(red_members[0]) == _S_MEMBER_KEYS
    # 脱敏字段确实缺席：联系方式/凭据类键在两面都不出网（S 面结构性保证）
    for key in _SENSITIVE_KEYS:
        assert key not in red_members[0]
        assert key not in full_members[0]

    full_orgs, _ = org_svc.list_organizations(tenant["id"], limit=20, cursor=None)
    red_orgs, _ = org_svc.list_organizations(
        tenant["id"], limit=20, cursor=None, redacted=True
    )
    assert "version" in full_orgs[0]
    assert "version" not in red_orgs[0]
    assert set(red_orgs[0]) == set(full_orgs[0]) - {"version"}
    assert set(red_orgs[0]) == _S_ORG_KEYS


def test_list_members_scope_shapes_fail_closed_and_m_face_unfiltered(
    make_tenant, make_organization, make_membership
):
    tenant = make_tenant()
    org_in = make_organization(tenant_id=tenant["id"], name="形状甲组织")
    org_out = make_organization(tenant_id=tenant["id"], parent_id=org_in["id"], name="形状乙组织")
    m1 = make_membership(
        tenant_id=tenant["id"], organization_id=org_in["id"], display_name="甲"
    )
    m2 = make_membership(
        tenant_id=tenant["id"], organization_id=org_out["id"], display_name="乙"
    )
    m3 = make_membership(
        tenant_id=tenant["id"], organization_id=None, display_name="丙"
    )

    # None（M 面默认）：权限门面不按资源范围过滤
    rows, _ = mem_svc.list_members(tenant["id"], limit=20, cursor=None)
    assert {r["id"] for r in rows} == {m1["id"], m2["id"], m3["id"]}

    # 对象形状：member_ids 点名优先
    rows, _ = mem_svc.list_members(
        tenant["id"],
        limit=20,
        cursor=None,
        resource_scope={"member_ids": [m3["id"]], "organization_ids": [org_in["id"]]},
    )
    assert [r["id"] for r in rows] == [m3["id"]]

    # 对象形状：organization_ids 圈组织——组内成员在，跨组织/无组织成员不在
    rows, _ = mem_svc.list_members(
        tenant["id"],
        limit=20,
        cursor=None,
        resource_scope={"organization_ids": [org_in["id"]]},
    )
    assert [r["id"] for r in rows] == [m1["id"]]

    # 认不出的形状/键：fail-closed 空列表（空对象、无关键、标量、布尔都一样）
    for scope in ({}, {"connection_ids": ["c1"]}, "all", 7, True, 0.5):
        rows, cursor = mem_svc.list_members(
            tenant["id"], limit=20, cursor=None, resource_scope=scope
        )
        assert rows == [], f"scope={scope!r} 应 fail-closed"
        assert cursor is None

    # 数组形状（校验层宽容）：元素按成员 id 收口；空数组=空范围
    rows, _ = mem_svc.list_members(
        tenant["id"], limit=20, cursor=None, resource_scope=[m1["id"], m2["id"]]
    )
    assert [r["id"] for r in rows] == [m1["id"], m2["id"]]
    rows, _ = mem_svc.list_members(tenant["id"], limit=20, cursor=None, resource_scope=[])
    assert rows == []


def test_list_members_scope_applies_across_cursor_pages(
    make_tenant, make_organization, make_membership
):
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="分页范围组织")
    inside = [
        make_membership(
            tenant_id=tenant["id"], organization_id=org["id"], display_name=f"范围内{index}"
        )
        for index in range(3)
    ]
    make_membership(tenant_id=tenant["id"], organization_id=None, display_name="范围外")

    scope = {"organization_ids": [org["id"]]}
    page1, cursor1 = mem_svc.list_members(
        tenant["id"], limit=2, cursor=None, resource_scope=scope
    )
    assert len(page1) == 2
    assert cursor1 == page1[-1]["id"]
    page2, cursor2 = mem_svc.list_members(
        tenant["id"], limit=2, cursor=cursor1, resource_scope=scope
    )
    assert cursor2 is None
    seen = [row["id"] for row in page1] + [row["id"] for row in page2]
    # 过滤发生在查询侧：两页合计恰好三条范围内成员，范围外行任何一页都不出现
    assert seen == [m["id"] for m in inside]


def test_list_organizations_scope_shapes_and_redacted_projection(
    make_tenant, make_organization
):
    tenant = make_tenant()
    root = make_organization(tenant_id=tenant["id"], name="根组织")
    child = make_organization(tenant_id=tenant["id"], parent_id=root["id"], name="子组织")

    rows, _ = org_svc.list_organizations(
        tenant["id"], limit=20, cursor=None, resource_scope={"organization_ids": [child["id"]]}
    )
    assert [r["id"] for r in rows] == [child["id"]]
    # 对象缺 organization_ids、标量、空对象：fail-closed
    for scope in ({}, {"member_ids": [root["id"]]}, "all", 3):
        rows, _ = org_svc.list_organizations(
            tenant["id"], limit=20, cursor=None, resource_scope=scope
        )
        assert rows == [], f"scope={scope!r} 应 fail-closed"
    # 数组形状：元素按组织 id 收口
    rows, _ = org_svc.list_organizations(
        tenant["id"], limit=20, cursor=None, resource_scope=[root["id"]]
    )
    assert [r["id"] for r in rows] == [root["id"]]
    # M 面默认不过滤
    rows, _ = org_svc.list_organizations(tenant["id"], limit=20, cursor=None)
    assert {r["id"] for r in rows} == {root["id"], child["id"]}
