"""P 面租户管理与域名验证意图（F02 API02）+ M 面域名脱敏列表。

钉住契约要点：P 独立 Cookie（M Cookie 打 P 端点 401、P Cookie 打 M 端点 401）、
平台权限门（platform.tenant.create/read/update 种子码，无权 403）、PATCH 白名单
（多余字段 422；SM02 archived 终态 409）、If-Match 428/409 CAS、CreateTenant 必填
字段 plan_id/admin_email 边界接收（套餐列与初始管理员开通语义未建，DEC09）且同
code 冲突零部分写入（AC02.01）、域名创建只登记意图（DB verified_at NULL/enabled=0，
明文 TXT 目标值仅 201 一次、库存 sha256，不探测任何用户 URL）、verify→202
Platform Job 且同域版本复用 pending/running/retrying 意图、M GET /domains 脱敏
且按租户隔离（domains.read 门）。全部为虚构合成数据。
"""

import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pyotp
import pytest
from sqlalchemy import text
from totp_helpers import _totp_now

from app.modules.identity import security as sec
from app.modules.identity.services import tenant_admin as ta_svc
from app.modules.identity.services.common import ServiceError
from app.modules.identity.services.platform_admin import create_platform_admin

# 与 rev1 迁移种子一致的 platform_admin 角色/权限 ID：clean_tables 清种子后按同款重建
_BOOTSTRAP_ROLE_ID = "00000000-0000-4000-8000-000000000201"
_BOOTSTRAP_PERMISSIONS = (
    "platform.tenant.create",
    "platform.tenant.read",
    "platform.tenant.update",
    "platform.support.request",
    "platform.audit.read",
    "platform.jobs.read",
)
_ORIGIN = {"Origin": "http://testserver"}

_JOB_KEYS = {
    "id",
    "kind",
    "status",
    "processed",
    "succeeded",
    "failed",
    "resource",
    "result_resource",
    "error_code",
    "created_at",
    "status_url",
    "version",
    "retry_of_job_id",
    "cancel_requested_at",
}
_TENANT_KEYS = {"id", "code", "name", "description", "status", "timezone", "expires_at", "version"}
_DOMAIN_KEYS = {"id", "host", "verified_at", "enabled", "version"}


def _error(excinfo) -> ServiceError:
    err = excinfo.value
    assert isinstance(err, ServiceError)
    return err


def _write_headers(csrf: str, **extra: str) -> dict[str, str]:
    return {"Origin": "http://testserver", "X-CSRF-Token": csrf, **extra}


def _create_payload(**overrides) -> dict:
    payload = {
        "code": f"acme-{uuid.uuid4().hex[:8]}",
        "name": "ACME 合成租户",
        "timezone": "Asia/Shanghai",
        "plan_id": str(uuid.uuid4()),
        "admin_email": "admin@synth.example",
        "expires_at": None,
    }
    payload.update(overrides)
    return payload


@pytest.fixture()
def seeded_platform_admin_role(clean_tables, db_engine):
    """clean_tables 连迁移种子一并清空：platform_admin 角色与权限授予按迁移同款重建。"""
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO platform_roles (id, created_at, updated_at, version, code,"
                " name, enabled) VALUES"
                " (UNHEX(REPLACE(:id,'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                " 'platform_admin', '平台管理员', 1)"
            ),
            {"id": _BOOTSTRAP_ROLE_ID},
        )
        for permission_code in _BOOTSTRAP_PERMISSIONS:
            conn.execute(
                text(
                    "INSERT INTO platform_role_permissions (id, created_at, updated_at,"
                    " version, role_id, permission_code) VALUES"
                    " (UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                    " UNHEX(REPLACE(:id,'-','')), :code)"
                ),
                {"id": _BOOTSTRAP_ROLE_ID, "code": permission_code},
            )
    return _BOOTSTRAP_ROLE_ID


def _seed_platform_role(db_engine, role_code: str, permission_codes: tuple[str, ...]) -> str:
    """自建平台角色（P 权限门用例）：授予指定平台码，id 由 UUID() 生成。"""
    role_id = str(uuid.uuid4())
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO platform_roles (id, created_at, updated_at, version, code,"
                " name, enabled) VALUES"
                " (UNHEX(REPLACE(:id,'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                " :code, :code, 1)"
            ),
            {"id": role_id, "code": role_code},
        )
        for permission_code in permission_codes:
            conn.execute(
                text(
                    "INSERT INTO platform_role_permissions (id, created_at, updated_at,"
                    " version, role_id, permission_code) VALUES"
                    " (UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), 1,"
                    " UNHEX(REPLACE(:id,'-','')), :code)"
                ),
                {"id": role_id, "code": permission_code},
            )
    return role_id


def _p_login(client, email: str, password: str, *, role_code: str = "platform_admin") -> str:
    """初始化平台管理员 + enrollments 完成 MFA 绑定 + 登录换 P Cookie，返回 P CSRF。"""
    result = create_platform_admin(email, "运维管理员", password, role_code=role_code)
    started = client.post(
        "/api/v1/platform-auth/mfa/enrollments",
        json={"enrollment_challenge_id": result["enrollment_challenge_id"]},
        headers=_ORIGIN,
    )
    assert started.status_code == 201, started.text
    secret = parse_qs(urlparse(started.json()["data"]["otpauth_uri"]).query)["secret"][0]
    confirmed = client.post(
        f"/api/v1/platform-auth/mfa/enrollments/{result['enrollment_challenge_id']}/confirm",
        json={"code": _totp_now(secret)},
        headers=_ORIGIN,
    )
    assert confirmed.status_code == 204, confirmed.text
    challenge = client.post(
        "/api/v1/platform-auth/login",
        json={"email": email, "password": password},
        headers=_ORIGIN,
    )
    assert challenge.status_code == 202, challenge.text
    verified = client.post(
        "/api/v1/platform-auth/mfa/verify",
        json={
            "challenge_id": challenge.json()["data"]["challenge_id"],
            "code": _totp_now(secret),
        },
        headers=_ORIGIN,
    )
    assert verified.status_code == 200, verified.text
    csrf = client.get("/api/v1/platform-auth/csrf").json()["data"]["token"]
    return csrf


def _m_login(
    client,
    db_engine,
    make_tenant,
    make_user,
    mfa_keyring,
    *,
    codes: tuple[str, ...] = ("domains.read",),
    login_name: str = "dommgr",
):
    """种 active 成员 + 角色权限码并完成 M 登录（照组织/成员用例同款工厂）。
    domains.read 不在 ADMIN_PERMISSIONS：无 MFA 直登；codes=() 得零权限成员。"""
    from app.modules.identity.security import hash_password

    needs_mfa = bool(set(codes) & sec.ADMIN_PERMISSIONS)
    tenant = make_tenant()
    user_id = str(uuid.uuid4())
    mfa_secret = pyotp.random_base32() if needs_mfa else None
    mfa_ref = (
        mfa_keyring.encrypt(mfa_secret, context=f"user-mfa:{user_id}")
        if mfa_secret
        else None
    )
    user = make_user(
        id=user_id,
        password_hash=hash_password("correct-password-123"),
        mfa_secret_ref=mfa_ref,
    )
    member_id = str(uuid.uuid4())
    now = user["created_at"]
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,"
                " login_name,display_name,status,authz_version)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,"
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,'Domain Manager','active',1)"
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
            connection.execute(
                text(
                    "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:r,'-','')),:now,:now,1,"
                    " :name,1)"
                ),
                {"t": tenant["id"], "r": role_id, "now": now, "name": f"role-{login_name}"},
            )
            connection.execute(
                text(
                    "INSERT INTO role_permissions"
                    " (tenant_id,id,created_at,updated_at,version,role_id,permission_code)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    " UNHEX(REPLACE(:r,'-','')),:code)"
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
            # 成员挂上角色（member_role 授予链），否则 permissions() 查不到任何码
            connection.execute(
                text(
                    "INSERT INTO member_roles"
                    " (tenant_id,id,created_at,updated_at,version,membership_id,role_id)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:i,'-','')),:now,:now,1,"
                    " UNHEX(REPLACE(:m,'-','')),UNHEX(REPLACE(:r,'-','')))"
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
            "password": "correct-password-123",
        },
        headers=_ORIGIN,
    )
    assert login.status_code in (200, 202), login.text
    if login.status_code == 202:
        verified = client.post(
            "/api/v1/auth/mfa/verify",
            json={
                "challenge_id": login.json()["data"]["challenge_id"],
                "code": _totp_now(mfa_secret),
            },
            headers=_ORIGIN,
        )
        assert verified.status_code == 200, verified.text
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    return tenant, csrf


# ---- P 面全流程：创建/列表/详情/改写/重复 code ----


def test_p_tenant_lifecycle_create_list_get_patch(
    client, db_engine, seeded_platform_admin_role
):
    csrf = _p_login(client, "ops@synth.cn", "Passw0rd!123")
    headers = _write_headers(csrf)

    empty = client.get("/api/v1/tenants")
    assert empty.status_code == 200
    assert empty.json()["data"] == []
    assert empty.json()["page"] == {"limit": 20, "next_cursor": None}

    expiry = (datetime.now(UTC) + timedelta(days=1)).replace(microsecond=0)
    created = client.post(
        "/api/v1/tenants",
        json=_create_payload(
            code="acme-p3",
            name="ACME 平台面",
            expires_at=expiry.strftime("%Y-%m-%dT%H:%M:%SZ"),
        ),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    # Tenant DTO 白名单：无 plan_id/admin_email（写入侧契约字段且 tenants 无列，DEC09）
    assert set(data) == _TENANT_KEYS
    assert data["code"] == "acme-p3"
    assert data["name"] == "ACME 平台面"
    assert data["status"] == "active"
    assert data["description"] is None
    assert data["expires_at"] == expiry.strftime("%Y-%m-%dT%H:%M:%S.000000Z")
    assert data["version"] == 1
    assert created.headers["location"] == f"/api/v1/tenants/{data['id']}"
    assert created.headers["etag"] == '"1"'

    listed = client.get("/api/v1/tenants")
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()["data"]] == [data["id"]]

    detail = client.get(f"/api/v1/tenants/{data['id']}")
    assert detail.status_code == 200
    assert detail.headers["etag"] == '"1"'
    assert detail.json()["data"] == data

    missing = client.get(f"/api/v1/tenants/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    patched = client.patch(
        f"/api/v1/tenants/{data['id']}",
        json={"name": "ACME 改名", "description": "平台面备注"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert patched.status_code == 200, patched.text
    patched_data = patched.json()["data"]
    assert patched_data["name"] == "ACME 改名"
    assert patched_data["description"] == "平台面备注"
    assert patched_data["version"] == 2
    assert patched.headers["etag"] == '"2"'

    # AC02.01：同 code 冲突明确且零部分写入（不生成部分成员/套餐）
    dup = client.post(
        "/api/v1/tenants", json=_create_payload(code="acme-p3"), headers=headers
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "STATE_CONFLICT"
    assert dup.json()["error"]["message"] == "租户代码已存在"
    with db_engine.connect() as conn:
        tenants = conn.execute(
            text("SELECT COUNT(*) FROM tenants WHERE code='acme-p3'")
        ).scalar_one()
        members = conn.execute(text("SELECT COUNT(*) FROM memberships")).scalar_one()
    assert tenants == 1
    assert members == 0

    # P 会话打 M 端点：M 只认 wa_session → 401（凭据互斥的另一向）
    m_side = client.get("/api/v1/domains")
    assert m_side.status_code == 401
    assert m_side.json()["error"]["code"] == "AUTH_REQUIRED"


def test_p_endpoints_reject_m_cookie(client, seeded_platform_admin_role):
    # M Cookie 不能换取 P 面访问（DEC11/SM01）：P 路由只读独立 Cookie，不认 wa_session
    client.cookies.set("wa_session", "any-value")

    listed = client.get("/api/v1/tenants")
    detail = client.get(f"/api/v1/tenants/{uuid.uuid4()}")
    created = client.post("/api/v1/tenants", json=_create_payload(), headers=_ORIGIN)

    for response in (listed, detail, created):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_p_without_permission_is_403_read_allowed(
    client, db_engine, seeded_platform_admin_role
):
    _seed_platform_role(db_engine, "tenant_readonly", ("platform.tenant.read",))
    csrf = _p_login(client, "reader@synth.cn", "Passw0rd!123", role_code="tenant_readonly")

    allowed = client.get("/api/v1/tenants")
    assert allowed.status_code == 200

    denied = client.post(
        "/api/v1/tenants", json=_create_payload(), headers=_write_headers(csrf)
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    # 读权也盖不住写面：PATCH 租户同样按 platform.tenant.update 门 403
    denied_patch = client.patch(
        f"/api/v1/tenants/{uuid.uuid4()}",
        json={"name": "改"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert denied_patch.status_code == 403
    assert denied_patch.json()["error"]["code"] == "FORBIDDEN"


# ---- PATCH 白名单 / If-Match CAS / SM02 archived 终态 ----


def test_patch_whitelist_if_match_and_archived_terminal(
    client, db_engine, seeded_platform_admin_role
):
    csrf = _p_login(client, "ops@synth.cn", "Passw0rd!123")
    headers = _write_headers(csrf)
    created = client.post("/api/v1/tenants", json=_create_payload(), headers=headers)
    assert created.status_code == 201, created.text
    tenant_id = created.json()["data"]["id"]

    # 白名单外字段（code 创建后不可变）：DTO extra=forbid → 422 VALIDATION_FAILED
    extra = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"code": "hacked"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert extra.status_code == 422
    assert extra.json()["error"]["code"] == "VALIDATION_FAILED"

    missing = client.patch(
        f"/api/v1/tenants/{tenant_id}", json={"name": "无 If-Match"}, headers=headers
    )
    assert missing.status_code == 428
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    stale = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"name": "陈旧版本"},
        headers=_write_headers(csrf, **{"If-Match": '"99"'}),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
    assert stale.json()["error"]["details"] == [{"field": "version", "reason": "stale"}]

    malformed = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"name": "坏格式"},
        headers=_write_headers(csrf, **{"If-Match": "version-one"}),
    )
    assert malformed.status_code == 400
    assert malformed.json()["error"]["code"] == "INVALID_REQUEST"

    # 空 PATCH：不叠版本（没有任何字段被改写）
    noop = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert noop.status_code == 200
    assert noop.json()["data"]["version"] == 1

    # 裸时间（无偏移）按 UTC 解释落库；显式 null 清除到期
    expiry = (datetime.now(UTC) + timedelta(days=1)).replace(microsecond=0)
    naive = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"expires_at": expiry.strftime("%Y-%m-%dT%H:%M:%S")},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert naive.status_code == 200, naive.text
    assert naive.json()["data"]["expires_at"] == expiry.strftime("%Y-%m-%dT%H:%M:%S.000000Z")
    cleared = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"expires_at": None},
        headers=_write_headers(csrf, **{"If-Match": '"2"'}),
    )
    assert cleared.status_code == 200
    assert cleared.json()["data"]["expires_at"] is None
    assert cleared.json()["data"]["version"] == 3

    # plan_id 白名单内：接受并推进版本；套餐列未建（DEC09/T11）只透传不落库
    plan = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"plan_id": str(uuid.uuid4())},
        headers=_write_headers(csrf, **{"If-Match": '"3"'}),
    )
    assert plan.status_code == 200, plan.text
    assert plan.json()["data"]["version"] == 4

    # 非法状态枚举 / 非法时区：422
    bad_status = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"status": "zombie"},
        headers=_write_headers(csrf, **{"If-Match": '"4"'}),
    )
    assert bad_status.status_code == 422
    bad_tz = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"timezone": "Mars/Base"},
        headers=_write_headers(csrf, **{"If-Match": '"4"'}),
    )
    assert bad_tz.status_code == 422

    # SM02.tenant：active → archived 允许；archived 终态不能改回 active
    archived = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"status": "archived"},
        headers=_write_headers(csrf, **{"If-Match": '"4"'}),
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["data"]["status"] == "archived"
    assert archived.json()["data"]["version"] == 5

    revive = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"status": "active"},
        headers=_write_headers(csrf, **{"If-Match": '"5"'}),
    )
    assert revive.status_code == 409
    assert revive.json()["error"]["code"] == "STATE_CONFLICT"
    assert revive.json()["error"]["message"] == "归档租户不能改回其他状态"


def test_create_tenant_boundary_validation(client, db_engine, seeded_platform_admin_role):
    csrf = _p_login(client, "ops@synth.cn", "Passw0rd!123")
    headers = _write_headers(csrf)

    bad_tz = client.post(
        "/api/v1/tenants", json=_create_payload(timezone="Mars/Base"), headers=headers
    )
    assert bad_tz.status_code == 422

    bad_email = client.post(
        "/api/v1/tenants", json=_create_payload(admin_email="not-an-email"), headers=headers
    )
    assert bad_email.status_code == 422

    bad_plan = client.post(
        "/api/v1/tenants", json=_create_payload(plan_id="not-a-uuid"), headers=headers
    )
    assert bad_plan.status_code == 422

    # 空白名：schema min_length 过（纯空格），服务层 strip 后拒 400
    blank_name = client.post(
        "/api/v1/tenants", json=_create_payload(name="   "), headers=headers
    )
    assert blank_name.status_code == 400
    assert blank_name.json()["error"]["code"] == "INVALID_REQUEST"


# ---- 域名：创建意图不生效 / 全局唯一 / 字面校验不触网 ----


def test_domain_create_intent_not_effective_and_masked(
    client, db_engine, make_tenant, seeded_platform_admin_role
):
    tenant = make_tenant()
    csrf = _p_login(client, "ops@synth.cn", "Passw0rd!123")
    headers = _write_headers(csrf)

    created = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains",
        json={"host": "  Shop.Example.COM "},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert set(data) == _DOMAIN_KEYS | {"dns_verification_target"}
    assert data["host"] == "shop.example.com"  # 去空白转小写规范化
    assert data["verified_at"] is None
    assert data["enabled"] is False
    assert data["version"] == 1
    assert created.headers["location"] == (
        f"/api/v1/tenants/{tenant['id']}/domains/{data['id']}"
    )
    target = data["dns_verification_target"]
    assert target.startswith("wa-domain-verification=")
    assert len(target) <= 255
    token = target.split("=", 1)[1]
    assert token

    # DB 断言：意图不生效——verified_at/enabled 未变，库存 sha256 不是明文
    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT verified_at, enabled, verification_hash FROM tenant_domains"
                " WHERE host='shop.example.com'"
            )
        ).one()
    assert row.verified_at is None
    assert row.enabled == 0  # 裸 SQL 走 TINYINT，驱动回 int；未验证即禁用
    assert row.verification_hash == sec.token_hash(token)
    assert row.verification_hash != token

    # P 列表回读：脱敏 DomainView——无 verification_hash、无明文目标值（明文只 201 一次）
    p_list = client.get(f"/api/v1/tenants/{tenant['id']}/domains")
    assert p_list.status_code == 200
    p_rows = p_list.json()["data"]
    assert len(p_rows) == 1
    assert set(p_rows[0]) == _DOMAIN_KEYS

    # 全局唯一 host（O3）：另一租户再建同 host → 409 固定文案，不泄露归属
    other = make_tenant()
    dup = client.post(
        f"/api/v1/tenants/{other['id']}/domains",
        json={"host": "shop.example.com"},
        headers=headers,
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["message"] == "域名已存在"

    # 裸 tenant 不存在 → 404（权限门与 CSRF 先过，查找语义在服务层）
    missing = client.post(
        f"/api/v1/tenants/{uuid.uuid4()}/domains",
        json={"host": "nx.example"},
        headers=headers,
    )
    assert missing.status_code == 404

    # 字面校验拒绝通配与 URL 形态——绝不探测任何用户 URL
    wildcard = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains",
        json={"host": "*.example.com"},
        headers=headers,
    )
    assert wildcard.status_code == 422
    url_shaped = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains",
        json={"host": "https://example.com/x"},
        headers=headers,
    )
    assert url_shaped.status_code == 422


def test_domain_verify_records_and_reuses_platform_job(
    client, db_engine, make_tenant, seeded_platform_admin_role
):
    tenant = make_tenant()
    csrf = _p_login(client, "ops@synth.cn", "Passw0rd!123")
    headers = _write_headers(csrf)
    domain = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains",
        json={"host": "verify.example"},
        headers=headers,
    ).json()["data"]

    verify = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains/{domain['id']}/verify",
        json={},
        headers=headers,
    )
    assert verify.status_code == 202, verify.text
    job = verify.json()["data"]
    assert set(job) == _JOB_KEYS
    assert job["kind"] == "domain_verification"
    # 创建后只排队，worker 取得真实 TXT 证据前不假装 succeeded。
    assert job["status"] == "pending"
    assert (job["processed"], job["succeeded"], job["failed"]) == (0, 0, 0)
    assert job["resource"]["type"] == "domain"
    assert job["resource"]["id"] == domain["id"]
    assert job["resource"]["url"] is None  # 单资源 GET 面契约未定义，不谎报读取地址
    assert job["status_url"] == f"/api/v1/platform-jobs/{job['id']}"
    assert job["version"] >= 1

    # P 操作者是 platform_member；域名状态仍未生效。
    with db_engine.connect() as conn:
        run = conn.execute(
            text(
                "SELECT kind, status, processed, succeeded, failed, attempt,"
                " initiator_type, resource_type, expected_resource_version"
                " FROM platform_job_runs"
                " WHERE id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"i": job["id"]},
        ).one()
        domain_row = conn.execute(
            text(
                "SELECT verified_at, enabled FROM tenant_domains"
                " WHERE host='verify.example'"
            )
        ).one()
    assert run.kind == "domain_verification"
    assert run.status == "pending"
    assert (run.processed, run.succeeded, run.failed) == (0, 0, 0)
    assert run.attempt == 0
    assert run.initiator_type == "platform_member"
    assert run.resource_type == "domain"
    assert run.expected_resource_version == domain["version"]
    assert domain_row.verified_at is None
    assert domain_row.enabled == 0

    repeated = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains/{domain['id']}/verify",
        json={},
        headers=headers,
    )
    assert repeated.status_code == 202, repeated.text
    assert repeated.json()["data"]["id"] == job["id"]

    platform_detail = client.get(f"/api/v1/platform-jobs/{job['id']}")
    assert platform_detail.status_code == 200, platform_detail.text
    assert platform_detail.json()["data"]["kind"] == "domain_verification"

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE tenant_domains SET verified_at=UTC_TIMESTAMP(6),"
                " enabled=1, version=version+1 WHERE host='verify.example'"
            )
        )
    already_verified = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains/{domain['id']}/verify",
        json={},
        headers=headers,
    )
    assert already_verified.status_code == 409
    assert already_verified.json()["error"]["code"] == "STATE_CONFLICT"

    # 他租户路径下的域名 id → 404（域名单归属过滤，防跨租户指认）
    other = make_tenant()
    not_mine = client.post(
        f"/api/v1/tenants/{other['id']}/domains/{domain['id']}/verify",
        json={},
        headers=headers,
    )
    assert not_mine.status_code == 404
    assert not_mine.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    # 不存在域名 → 404
    unknown = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains/{uuid.uuid4()}/verify",
        json={},
        headers=headers,
    )
    assert unknown.status_code == 404


# ---- M 面 GET /domains：脱敏、租户隔离、权限门 ----


def test_m_domains_masked_and_tenant_isolated(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant_a, _ = _m_login(
        client, db_engine, make_tenant, make_user, mfa_keyring, login_name="dommgr"
    )
    # 另一租户的域名（服务层直插同款未验证行）：不得出现在 A 的列表
    tenant_b = make_tenant()
    ta_svc.create_domain(tenant_a["id"], host="a-one.example")
    ta_svc.create_domain(tenant_a["id"], host="a-two.example")
    ta_svc.create_domain(tenant_b["id"], host="b-other.example")

    listed = client.get("/api/v1/domains")
    assert listed.status_code == 200
    rows = listed.json()["data"]
    assert {row["host"] for row in rows} == {"a-one.example", "a-two.example"}
    # 脱敏 DTO：只回契约字段，不出 tenant_id/verification_hash
    for row in rows:
        assert set(row) == _DOMAIN_KEYS
        assert row["verified_at"] is None
        assert row["enabled"] is False
    assert listed.json()["page"]["limit"] == 20

    # 游标分页（§1 禁止默认无限范围）
    page1 = client.get("/api/v1/domains?limit=1")
    assert page1.status_code == 200
    assert len(page1.json()["data"]) == 1
    next_cursor = page1.json()["page"]["next_cursor"]
    assert next_cursor
    page2 = client.get(f"/api/v1/domains?limit=1&cursor={next_cursor}")
    assert page2.status_code == 200
    assert len(page2.json()["data"]) == 1
    assert page2.json()["data"][0]["id"] != page1.json()["data"][0]["id"]
    assert page2.json()["page"]["next_cursor"] is None


def test_m_domains_requires_session_and_permission(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    # 无 M 会话 → 401
    anon = client.get("/api/v1/domains")
    assert anon.status_code == 401
    assert anon.json()["error"]["code"] == "AUTH_REQUIRED"

    # 零权限成员 → 403（domains.read 门，菜单/会话不等于授权）
    _m_login(client, db_engine, make_tenant, make_user, mfa_keyring, codes=())
    denied = client.get("/api/v1/domains")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"


# ---- 服务层直调：TOCTOU 唯一键兜底、游标/未知键守卫 ----


def test_code_integrity_fallback_is_fixed_message(make_tenant, db_engine, monkeypatch):
    """预检被抹掉后 INSERT 撞 uq_tenants_code：回固定文案，绝不携带 str(exc)（P2 教训），
    且零部分写入（AC02.01）。"""
    make_tenant(code="dup-code")
    monkeypatch.setattr(ta_svc, "_code_taken", lambda *args, **kwargs: False)

    with pytest.raises(ServiceError) as excinfo:
        ta_svc.create_tenant(
            code="dup-code",
            name="并发抢先",
            timezone="UTC",
            plan_id=str(uuid.uuid4()),
            admin_email="race@synth.example",
            expires_at=None,
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "租户代码已存在"
    with db_engine.connect() as conn:
        count = conn.execute(
            text("SELECT COUNT(*) FROM tenants WHERE code='dup-code'")
        ).scalar_one()
    assert count == 1


def test_host_integrity_fallback_is_fixed_message(
    make_tenant, db_engine, monkeypatch
):
    """预检被抹掉后 INSERT 撞 uq_tenant_domains_host：固定文案 + 仍只一行。"""
    tenant = make_tenant()
    ta_svc.create_domain(tenant["id"], host="taken.example")
    monkeypatch.setattr(ta_svc, "_host_taken", lambda *args, **kwargs: False)

    with pytest.raises(ServiceError) as excinfo:
        ta_svc.create_domain(tenant["id"], host="taken.example")
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "域名已存在"
    with db_engine.connect() as conn:
        count = conn.execute(
            text("SELECT COUNT(*) FROM tenant_domains WHERE host='taken.example'")
        ).scalar_one()
    assert count == 1


def test_update_unknown_change_key_rejected(make_tenant):
    tenant = make_tenant()
    with pytest.raises(ServiceError) as excinfo:
        ta_svc.update_tenant(
            tenant["id"], expected_version=1, changes={"code": "other"}
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("INVALID_REQUEST", 400)


def test_update_stale_version_is_version_conflict(make_tenant):
    tenant = make_tenant()
    with pytest.raises(ServiceError) as excinfo:
        ta_svc.update_tenant(
            tenant["id"], expected_version=99, changes={"name": "新"}
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("VERSION_CONFLICT", 409)
    assert err.details == [{"field": "version", "reason": "stale"}]


def test_service_name_length_guard(make_tenant):
    # schema max_length 会先 422，服务层超列宽守卫仍须自持（VARCHAR 防 Data too long 500）
    tenant = make_tenant()
    with pytest.raises(ServiceError) as excinfo:
        ta_svc.update_tenant(
            tenant["id"], expected_version=1, changes={"name": "名" * 81}
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("INVALID_REQUEST", 400)
    with pytest.raises(ServiceError) as excinfo:
        ta_svc.create_tenant(
            code="x",
            name="名" * 81,
            timezone="UTC",
            plan_id=str(uuid.uuid4()),
            admin_email="a@synth.example",
            expires_at=None,
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("INVALID_REQUEST", 400)


def test_list_tenants_cursor_guards(make_tenant):
    make_tenant()
    # 格式非法锚点与不存在锚点统一 400 固定文案，不泄露锚点是否存在
    for bad_cursor in ("not-a-uuid", str(uuid.uuid4())):
        with pytest.raises(ServiceError) as excinfo:
            ta_svc.list_tenants(limit=20, cursor=bad_cursor)
        err = _error(excinfo)
        assert (err.code, err.status_code) == ("INVALID_REQUEST", 400)
        assert err.message == "cursor 无效或已失效"


def test_list_domains_unknown_tenant_404(make_tenant):
    with pytest.raises(ServiceError) as excinfo:
        ta_svc.list_domains(str(uuid.uuid4()), limit=20, cursor=None)
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("RESOURCE_NOT_FOUND", 404)
