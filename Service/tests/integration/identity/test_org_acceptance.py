"""AC02/AC03 验收矩阵（T02-P3：组织·成员·角色 + P 面租户管理）。

断言清单以 docs/quality/ACCEPTANCE.md 的 AC02/AC03 行为准，全部经 HTTP 路由取证，
数据全部虚构合成（不使用截图号码/地址/密钥）：
- AC02.01：P 同 code 冲突 409 零部分写入；域名 host 全局唯一 409；域名创建与
  verify 只登记意图——verified_at/enabled 恒不生效，verify 只落 pending+attempt=0
  意图行（真实 DNS 核验拟建，不假装成功）；M /domains 脱敏读回同一未验证域名；
- AC02.02：组织建树 + 环移动 409 且无部分变更 + O2 单根兜底 + 跨租户父/组织
  关联 404；邀请只生效一次（accept 重放 409、过期 410、跨租户角色 422）；
- SM02 全迁移（invited→active 仅 accept、active⇄disabled、*→removed、removed
  终态）与改权即掉线（status/role_ids 变更后旧会话 /auth/me 401；仅 display_name
  变更不掉线——对照组钉住 token 切换机制真实有效，杜绝 401 断言空过）；
- AC03.01：授权天花板三处（角色创建/角色修改、成员改权、邀请发放）403 且零写入；
  菜单可见 ≠ API 授权；零权成员 PATCH 自己 role_ids → 403（自提权链回归 HIGH-1）；
- resource-grants 越租户 subject/resource 统一 404 且零落库（O9）；
- P 面租户 CRUD（If-Match 428 / CAS 409 / 白名单 422）+ M/P 凭据互斥双 401；
- GET /jobs/{id} 返回与发放响应同形的真实 Job（ETag、状态、资源 URL 可读）。
AC02.03（停用/到期后队列停发）、AC03.02（套餐/父子授权交集）、AC03.03（S 面
只读与撤销）不在 T02-P3 范围，运行记录标 not_run，不由本文件结果推断。
"""

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from sqlalchemy import text
from totp_helpers import _totp_now

from app.modules.identity import security as sec
from app.modules.identity.services.platform_admin import create_platform_admin

_ORIGIN = {"Origin": "http://testserver"}
_IDEM_KEY = "ac0203-invite-key-0123456789"  # 16-128 ASCII 合规样例

# 与 rev1 迁移种子一致的 platform_admin 角色/权限：clean_tables 连种子一并清掉后按同款重建
_BOOTSTRAP_ROLE_ID = "00000000-0000-4000-8000-000000000201"
_BOOTSTRAP_PERMISSIONS = (
    "platform.tenant.create",
    "platform.tenant.read",
    "platform.tenant.update",
    "platform.support.request",
    "platform.audit.read",
)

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
_DOMAIN_KEYS = {"id", "host", "verified_at", "enabled", "version"}
_MEMBER_VIEW_KEYS = {"id", "display_name", "organization_id", "status", "role_ids", "version"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _write_headers(csrf: str, **extra: str) -> dict[str, str]:
    return {"Origin": "http://testserver", "X-CSRF-Token": csrf, **extra}


def _seed_role(
    db_engine, tenant_id: str, name: str, codes: tuple[str, ...] = ()
) -> str:
    """种角色（可带权限码）：天花板/状态机用例的绑定目标，id 由 UUID 生成。"""
    role_id = str(uuid.uuid4())
    now = _now()
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:r,'-','')),:now,:now,1,:name,1)"
            ),
            {"t": tenant_id, "r": role_id, "now": now, "name": name},
        )
        if codes:
            conn.execute(
                text(
                    "INSERT INTO role_permissions"
                    " (tenant_id,id,created_at,updated_at,version,role_id,permission_code)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    " UNHEX(REPLACE(:r,'-','')),:code)"
                ),
                [
                    {
                        "t": tenant_id,
                        "id": str(uuid.uuid4()),
                        "now": now,
                        "r": role_id,
                        "code": code,
                    }
                    for code in codes
                ],
            )
    return role_id


def _seed_m_admin(
    client,
    db_engine,
    make_user,
    mfa_keyring,
    *,
    tenant_id: str,
    tenant_code: str,
    login_name: str,
    codes: tuple[str, ...],
) -> str:
    """种 active 成员 + 角色权限码并完成 M 登录：持管理码自动配 MFA 直登
    （P1 管理员强制 MFA），codes=() 得零权限直登成员。返回 CSRF token。"""
    needs_mfa = bool(set(codes) & sec.ADMIN_PERMISSIONS)
    user_id = str(uuid.uuid4())
    mfa_secret = pyotp.random_base32() if needs_mfa else None
    mfa_ref = (
        mfa_keyring.encrypt(mfa_secret, context=f"user-mfa:{user_id}")
        if mfa_secret
        else None
    )
    user = make_user(
        id=user_id,
        password_hash=sec.hash_password("correct-password-123"),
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
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,'验收管理员','active',1)"
            ),
            {
                "tenant": tenant_id,
                "member": member_id,
                "user": user["id"],
                "login_name": login_name,
                "now": now,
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
                {"t": tenant_id, "r": role_id, "now": now, "name": f"role-{login_name}"},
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
                        "t": tenant_id,
                        "id": str(uuid.uuid4()),
                        "now": now,
                        "r": role_id,
                        "code": code,
                    }
                    for code in codes
                ],
            )
            connection.execute(
                text(
                    "INSERT INTO member_roles (tenant_id,id,created_at,updated_at,version,"
                    " membership_id,role_id)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:i,'-','')),:now,:now,1,"
                    " UNHEX(REPLACE(:m,'-','')),UNHEX(REPLACE(:r,'-','')))"
                ),
                {"t": tenant_id, "i": str(uuid.uuid4()), "now": now, "m": member_id, "r": role_id},
            )
    if mfa_secret:
        challenge = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": tenant_code,
                "username": login_name,
                "password": "correct-password-123",
            },
            headers=_ORIGIN,
        )
        assert challenge.status_code == 202, challenge.text
        verified = client.post(
            "/api/v1/auth/mfa/verify",
            json={
                "challenge_id": challenge.json()["data"]["challenge_id"],
                "code": _totp_now(mfa_secret),
            },
            headers=_ORIGIN,
        )
        assert verified.status_code == 200, verified.text
    else:
        login = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": tenant_code,
                "username": login_name,
                "password": "correct-password-123",
            },
            headers=_ORIGIN,
        )
        assert login.status_code == 200, login.text
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    assert csrf
    return csrf


def _m_session(
    client,
    db_engine,
    make_tenant,
    make_user,
    mfa_keyring,
    *,
    login_name: str = "acmgr",
    codes: tuple[str, ...] = (),
):
    """工厂租户 + 管理成员 + M 登录：返回 (租户行, CSRF)。"""
    tenant = make_tenant()
    csrf = _seed_m_admin(
        client,
        db_engine,
        make_user,
        mfa_keyring,
        tenant_id=tenant["id"],
        tenant_code=tenant["code"],
        login_name=login_name,
        codes=codes,
    )
    return tenant, csrf


def _login_password(client, tenant, login_name: str) -> str:
    """直登（无管理码成员）并返回会话 token（改权即掉线用例的被踢主体）。

    先清 Cookie：手工 set 的 token 与服务端 Set-Cookie 域属性不同，不清会在
    CookieJar 里并存两个 wa_session，随后 cookies.get 抛 CookieConflict。"""
    client.cookies.clear()
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": login_name,
            "password": "correct-password-123",
        },
        headers=_ORIGIN,
    )
    assert login.status_code == 200, login.text
    token = client.cookies.get("wa_session")
    assert token
    return token


def _switch_token(client, token: str) -> None:
    """把测试客户端切到指定会话 token（单客户端双会话切换的核心工具）。"""
    client.cookies.clear()
    client.cookies.set("wa_session", token)


def _member_row(db_engine, tenant_id: str, member_id: str) -> tuple:
    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT status, version, authz_version FROM memberships"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                " AND id=UNHEX(REPLACE(:m,'-',''))"
            ),
            {"t": tenant_id, "m": member_id},
        ).one()
    return (row[0], row[1], row[2])


def _bound_role_ids(db_engine, tenant_id: str, member_id: str) -> list[str]:
    with db_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT LOWER(CONCAT_WS('-',SUBSTR(HEX(role_id),1,8),SUBSTR(HEX(role_id),9,4),"
                "SUBSTR(HEX(role_id),13,4),SUBSTR(HEX(role_id),17,4),SUBSTR(HEX(role_id),21))) "
                "FROM member_roles WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                " AND membership_id=UNHEX(REPLACE(:m,'-',''))"
            ),
            {"t": tenant_id, "m": member_id},
        ).all()
    return sorted(row[0] for row in rows)


def _seed_expired_invitation(
    db_engine, tenant_id: str, *, token: str, login_name: str = "latecomer"
) -> None:
    """过期邀请行（L3 过期 410 分支）：expires_at 已过、未消费。"""
    now = _now()
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO member_invitations"
                " (tenant_id,id,created_at,updated_at,version,email,login_name,organization_id,"
                " role_ids,token_hash,expires_at,consumed_at)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                " 'late.guest@example.com',:login_name,NULL,'[]',:hash,:exp,NULL)"
            ),
            {
                "t": tenant_id,
                "id": str(uuid.uuid4()),
                "now": now,
                "login_name": login_name,
                "hash": sec.token_hash(token),
                "exp": now - timedelta(hours=1),
            },
        )


def _invitation_row(db_engine, tenant_id: str, invitation_id: str) -> dict:
    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT consumed_at FROM member_invitations"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                " AND id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"t": tenant_id, "i": invitation_id},
        ).one()
    return {"consumed_at": row[0]}


def _invitation_count(db_engine) -> int:
    with db_engine.connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM member_invitations")).scalar_one()


def _tenant_payload(**overrides) -> dict:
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


def _p_login(client, email: str, password: str) -> str:
    """初始化平台管理员 + enrollments 完成 MFA 绑定 + 登录换 P Cookie，返回 P CSRF。"""
    result = create_platform_admin(email, "运维管理员", password)
    started = client.post(
        "/api/v1/platform-auth/mfa/enrollments",
        json={"enrollment_challenge_id": result["enrollment_challenge_id"]},
        headers=_ORIGIN,
    )
    assert started.status_code == 201, started.text
    from urllib.parse import parse_qs, urlparse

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
    assert csrf
    return csrf


def _invite(
    client,
    csrf: str,
    *,
    email: str = "juniper.wang@example.com",
    login_name: str = "invitee1",
    role_ids: tuple[str, ...] = (),
):
    return client.post(
        "/api/v1/members/invitations",
        json={"email": email, "login_name": login_name, "role_ids": list(role_ids)},
        headers=_write_headers(csrf, **{"Idempotency-Key": _IDEM_KEY}),
    )


@pytest.fixture()
def seeded_platform_admin_role(clean_tables, db_engine):
    """platform_admin 角色与权限授予按迁移同款重建（clean_tables 清种子后）。"""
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


# ---- AC02.01：租户唯一冲突零部分写入 + 域名意图不生效 + M 脱敏读回 ----


def test_ac0201_tenant_code_conflict_domain_intent_and_m_visibility(
    client, db_engine, make_user, mfa_keyring, seeded_platform_admin_role
):
    csrf = _p_login(client, "ops-ac0201@synth.cn", "Passw0rd!123")
    headers = _write_headers(csrf)

    # 同 code 冲突明确且零部分写入：不生成部分成员/套餐/组织
    created = client.post(
        "/api/v1/tenants", json=_tenant_payload(code="acme-ac0201"), headers=headers
    )
    assert created.status_code == 201, created.text
    tenant_id = created.json()["data"]["id"]
    assert created.headers["location"] == f"/api/v1/tenants/{tenant_id}"
    assert created.headers["etag"] == '"1"'
    dup = client.post(
        "/api/v1/tenants", json=_tenant_payload(code="acme-ac0201"), headers=headers
    )
    assert dup.status_code == 409, dup.text
    assert dup.json()["error"] == {
        "code": "STATE_CONFLICT",
        "message": "租户代码已存在",
        "details": None,
    }
    with db_engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT COUNT(*) FROM tenants WHERE code='acme-ac0201'")
            ).scalar_one()
            == 1
        )
        assert conn.execute(text("SELECT COUNT(*) FROM memberships")).scalar_one() == 0
        assert conn.execute(text("SELECT COUNT(*) FROM organizations")).scalar_one() == 0

    # 域名只登记验证意图：明文 TXT 目标值仅 201 一次，verified_at/enabled 不生效
    domain = client.post(
        f"/api/v1/tenants/{tenant_id}/domains",
        json={"host": "  Portal.Synth.Example "},
        headers=headers,
    )
    assert domain.status_code == 201, domain.text
    domain_data = domain.json()["data"]
    assert set(domain_data) == _DOMAIN_KEYS | {"dns_verification_target"}
    assert domain_data["host"] == "portal.synth.example"
    assert domain_data["verified_at"] is None and domain_data["enabled"] is False
    target = domain_data["dns_verification_target"]
    assert target.startswith("wa-domain-verification=")
    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT verified_at, enabled, verification_hash FROM tenant_domains"
                " WHERE host='portal.synth.example'"
            )
        ).one()
    assert row.verified_at is None and row.enabled == 0
    assert row.verification_hash == sec.token_hash(target.split("=", 1)[1])
    assert row.verification_hash != target

    # host 全局唯一（O3）：另一租户同 host → 409 固定文案，且零落库
    other = client.post(
        "/api/v1/tenants", json=_tenant_payload(code="acme-other"), headers=headers
    )
    assert other.status_code == 201, other.text
    dup_host = client.post(
        f"/api/v1/tenants/{other.json()['data']['id']}/domains",
        json={"host": "portal.synth.example"},
        headers=headers,
    )
    assert dup_host.status_code == 409, dup_host.text
    assert dup_host.json()["error"]["message"] == "域名已存在"
    with db_engine.connect() as conn:
        assert (
            conn.execute(
                text("SELECT COUNT(*) FROM tenant_domains WHERE host='portal.synth.example'")
            ).scalar_one()
            == 1
        )

    # verify 只落 pending+attempt=0 意图行：不触网、不翻转域名状态（核验拟建）
    verify = client.post(
        f"/api/v1/tenants/{tenant_id}/domains/{domain_data['id']}/verify",
        headers=headers,
    )
    assert verify.status_code == 202, verify.text
    job = verify.json()["data"]
    assert set(job) == _JOB_KEYS
    assert job["status"] == "pending"
    assert (job["processed"], job["succeeded"], job["failed"]) == (0, 0, 0)
    assert job["resource"]["type"] == "domain"
    assert job["resource"]["id"] == domain_data["id"]
    # P 侧域名作业无 M 读取路由映射：url=null 是如实形状（契约 Job.resource.url 可空）
    assert job["resource"]["url"] is None
    assert job["status_url"] == f"/api/v1/jobs/{job['id']}"
    with db_engine.connect() as conn:
        run = conn.execute(
            text(
                "SELECT status, processed, attempt FROM job_runs"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                " AND id=UNHEX(REPLACE(:j,'-',''))"
            ),
            {"t": tenant_id, "j": job["id"]},
        ).one()
        dom = conn.execute(
            text(
                "SELECT verified_at, enabled FROM tenant_domains"
                " WHERE host='portal.synth.example'"
            )
        ).one()
    assert (run[0], run[1], run[2]) == ("pending", 0, 0)  # attempt=0：从未被领取
    assert dom[0] is None and dom[1] == 0  # 意图行不等于验证通过

    # 凭据互斥：只有 P Cookie 时打 M 端点 → 401（M 只认 wa_session）
    assert client.get("/api/v1/domains").status_code == 401

    # M 会话读回同一租户的未验证域名：脱敏列，verified_at/enabled 仍不生效
    _seed_m_admin(
        client,
        db_engine,
        make_user,
        mfa_keyring,
        tenant_id=tenant_id,
        tenant_code="acme-ac0201",
        login_name="mdom",
        codes=("domains.read",),
    )
    listed = client.get("/api/v1/domains")
    assert listed.status_code == 200, listed.text
    rows = listed.json()["data"]
    assert len(rows) == 1
    assert set(rows[0]) == _DOMAIN_KEYS
    assert rows[0]["host"] == "portal.synth.example"
    assert rows[0]["verified_at"] is None and rows[0]["enabled"] is False


# ---- AC02.02：组织建树 + 防环 + O2 单根 + 跨租户关联拒绝且无部分变更 ----


def test_ac0202_org_tree_cycle_single_root_and_cross_tenant_bindings(
    client, db_engine, make_tenant, make_user, make_membership, make_organization,
    mfa_keyring,
):
    tenant, csrf = _m_session(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="orgmgr",
        codes=(
            "organizations.read",
            "organizations.create",
            "organizations.update",
            "members.read",
            "members.update",
        ),
    )
    headers = _write_headers(csrf)

    root = client.post(
        "/api/v1/organizations",
        json={"name": "总部", "kind": "department"},
        headers=headers,
    )
    assert root.status_code == 201, root.text
    root_id = root.json()["data"]["id"]
    assert root.json()["data"]["parent_id"] is None
    child = client.post(
        "/api/v1/organizations",
        json={"name": "销售部", "kind": "agency", "parent_id": root_id},
        headers=headers,
    )
    assert child.status_code == 201, child.text
    child_id = child.json()["data"]["id"]
    grand = client.post(
        "/api/v1/organizations",
        json={"name": "华东组", "kind": "department", "parent_id": child_id},
        headers=headers,
    )
    assert grand.status_code == 201, grand.text
    grand_id = grand.json()["data"]["id"]

    # O2 单根：每租户第二个 root 撞唯一槽位 → 409 固定文案
    second_root = client.post(
        "/api/v1/organizations",
        json={"name": "第二根", "kind": "department"},
        headers=headers,
    )
    assert second_root.status_code == 409, second_root.text
    assert second_root.json()["error"]["message"] == "该租户已有根组织"

    # 环移动：把根挂到自身后代下 → 409，且拒绝不产生部分变更
    cycle = client.patch(
        f"/api/v1/organizations/{root_id}",
        json={"parent_id": grand_id},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert cycle.status_code == 409, cycle.text
    assert cycle.json()["error"]["code"] == "STATE_CONFLICT"
    assert "自身或其后代" in cycle.json()["error"]["message"]
    listed = client.get("/api/v1/organizations")
    assert listed.status_code == 200
    rows = {row["id"]: row for row in listed.json()["data"]}
    assert len(rows) == 3
    assert rows[root_id]["parent_id"] is None and rows[root_id]["version"] == 1
    assert rows[child_id]["parent_id"] == root_id
    assert rows[grand_id]["parent_id"] == child_id

    # 跨租户父组织 → 404：不接受把他租户节点接入本租户树
    foreign_org = make_organization(tenant_id=make_tenant()["id"], name="别家部门")
    cross_parent = client.post(
        "/api/v1/organizations",
        json={"name": "挂外户", "kind": "department", "parent_id": foreign_org["id"]},
        headers=headers,
    )
    assert cross_parent.status_code == 404, cross_parent.text
    assert cross_parent.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    listed_again = client.get("/api/v1/organizations")
    assert len(listed_again.json()["data"]) == 3  # 拒绝零插入

    # 成员放入 B 组织（他租户）→ 404，且归属保持前值（无部分变更）
    member = make_membership(
        tenant_id=tenant["id"], login_name="orgmember", status="active"
    )
    bound = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"organization_id": child_id},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert bound.status_code == 200, bound.text
    assert bound.json()["data"]["organization_id"] == child_id
    cross_org = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"organization_id": foreign_org["id"]},
        headers=_write_headers(csrf, **{"If-Match": '"2"'}),
    )
    assert cross_org.status_code == 404, cross_org.text
    assert cross_org.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    members = client.get("/api/v1/members")
    assert members.status_code == 200
    target = next(row for row in members.json()["data"] if row["id"] == member["id"])
    assert target["organization_id"] == child_id and target["version"] == 2


# ---- SM02 全迁移 + 改权即掉线（写侧；P2 读侧已有 authz_version 比对） ----


def test_sm02_transitions_and_authz_version_invalidation(
    client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
):
    from app.modules.identity.security import hash_password

    tenant, operator_csrf = _m_session(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="opmgr",
        codes=("members.read", "members.update"),
    )
    operator_token = client.cookies.get("wa_session")
    assert operator_token

    victim_user = make_user(password_hash=hash_password("correct-password-123"))
    victim = make_membership(
        tenant_id=tenant["id"],
        user_id=victim_user["id"],
        login_name="victim",
        display_name="目标成员",
        status="active",
    )
    victim_token = _login_password(client, tenant, "victim")
    assert client.get("/api/v1/auth/me").status_code == 200

    # 对照组：仅 display_name 变更不递增 authz_version——旧会话仍 200，
    # 同时证明本用例的 token 切换机制真实有效（杜绝后续 401 断言空过）
    _switch_token(client, operator_token)
    renamed = client.patch(
        f"/api/v1/members/{victim['id']}",
        json={"display_name": "改名不掉线"},
        headers=_write_headers(operator_csrf, **{"If-Match": '"1"'}),
    )
    assert renamed.status_code == 200, renamed.text
    assert _member_row(db_engine, tenant["id"], victim["id"]) == ("active", 2, 1)
    _switch_token(client, victim_token)
    assert client.get("/api/v1/auth/me").status_code == 200

    # active→disabled：改权即掉线——victim 旧会话下一次 /auth/me 401
    _switch_token(client, operator_token)
    disabled = client.patch(
        f"/api/v1/members/{victim['id']}",
        json={"status": "disabled"},
        headers=_write_headers(operator_csrf, **{"If-Match": '"2"'}),
    )
    assert disabled.status_code == 200, disabled.text
    assert _member_row(db_engine, tenant["id"], victim["id"]) == ("disabled", 3, 2)
    _switch_token(client, victim_token)
    kicked = client.get("/api/v1/auth/me")
    assert kicked.status_code == 401, kicked.text
    assert kicked.json()["error"]["code"] == "AUTH_REQUIRED"

    # disabled→active 恢复后重新登录（对照链完整：会话机制与掉线都可复现）
    _switch_token(client, operator_token)
    revived = client.patch(
        f"/api/v1/members/{victim['id']}",
        json={"status": "active"},
        headers=_write_headers(operator_csrf, **{"If-Match": '"3"'}),
    )
    assert revived.status_code == 200, revived.text
    victim_token2 = _login_password(client, tenant, "victim")
    _switch_token(client, victim_token2)
    assert client.get("/api/v1/auth/me").status_code == 200

    # role_ids 变更同样递增 authz_version：新会话也一样掉线
    _switch_token(client, operator_token)
    plain_role = _seed_role(db_engine, tenant["id"], "普通角色")
    repointed = client.patch(
        f"/api/v1/members/{victim['id']}",
        json={"role_ids": [plain_role]},
        headers=_write_headers(operator_csrf, **{"If-Match": '"4"'}),
    )
    assert repointed.status_code == 200, repointed.text
    assert _bound_role_ids(db_engine, tenant["id"], victim["id"]) == [plain_role]
    assert _member_row(db_engine, tenant["id"], victim["id"]) == ("active", 5, 4)
    _switch_token(client, victim_token2)
    role_kicked = client.get("/api/v1/auth/me")
    assert role_kicked.status_code == 401, role_kicked.text

    # SM02 其余迁移边（全部经路由取证）：
    _switch_token(client, operator_token)
    invited = make_membership(
        tenant_id=tenant["id"], login_name="invitee-x", status="invited"
    )
    # invited→active 的唯一合法边是 accept：PATCH 激活 → 409 指路文案
    activate = client.patch(
        f"/api/v1/members/{invited['id']}",
        json={"status": "active"},
        headers=_write_headers(operator_csrf, **{"If-Match": '"1"'}),
    )
    assert activate.status_code == 409, activate.text
    assert activate.json()["error"]["message"] == "邀请成员须经 accept 激活"
    # invited→removed 合法
    removed_from_invited = client.patch(
        f"/api/v1/members/{invited['id']}",
        json={"status": "removed"},
        headers=_write_headers(operator_csrf, **{"If-Match": '"1"'}),
    )
    assert removed_from_invited.status_code == 200, removed_from_invited.text

    # disabled→removed 合法
    m2 = make_membership(
        tenant_id=tenant["id"], login_name="m2-member", status="active"
    )
    m2_disabled = client.patch(
        f"/api/v1/members/{m2['id']}",
        json={"status": "disabled"},
        headers=_write_headers(operator_csrf, **{"If-Match": '"1"'}),
    )
    assert m2_disabled.status_code == 200, m2_disabled.text
    m2_removed = client.patch(
        f"/api/v1/members/{m2['id']}",
        json={"status": "removed"},
        headers=_write_headers(operator_csrf, **{"If-Match": '"2"'}),
    )
    assert m2_removed.status_code == 200, m2_removed.text

    # active→removed 合法，removed 是终态：再改任何字段 → 409
    final = client.patch(
        f"/api/v1/members/{victim['id']}",
        json={"status": "removed"},
        headers=_write_headers(operator_csrf, **{"If-Match": '"5"'}),
    )
    assert final.status_code == 200, final.text
    terminal = client.patch(
        f"/api/v1/members/{victim['id']}",
        json={"display_name": "终态改名"},
        headers=_write_headers(operator_csrf, **{"If-Match": '"6"'}),
    )
    assert terminal.status_code == 409, terminal.text
    assert terminal.json()["error"]["message"] == "已移除成员不可修改"
    assert _member_row(db_engine, tenant["id"], victim["id"]) == ("removed", 6, 5)


# ---- AC02.02：邀请全流程（发放→accept→重放 409→过期 410→跨租户 422 + 真实 Job） ----


def test_ac0202_invitation_issue_accept_replay_expire_with_real_job(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, csrf = _m_session(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="inviter",
        codes=("members.invite",),
    )
    role_id = _seed_role(db_engine, tenant["id"], "受邀角色")

    # 跨租户角色在插入前拒绝：accept 时的授予绝不越权
    foreign_role = _seed_role(db_engine, make_tenant()["id"], "他租户角色")
    cross = _invite(client, csrf, login_name="crossrole", role_ids=(foreign_role,))
    assert cross.status_code == 422, cross.text
    assert cross.json()["error"] == {
        "code": "VALIDATION_FAILED",
        "message": "role_ids 含非本租户角色",
        "details": None,
    }
    assert _invitation_count(db_engine) == 0  # 拒绝零插入

    # 发放 → 202 Job（同事务 succeeded 行）+ 明文令牌仅此一次
    created = _invite(client, csrf, login_name="newbie", role_ids=(role_id,))
    assert created.status_code == 202, created.text
    assert set(created.json()) == {"data", "invitation_token", "trace_id"}
    token = created.json()["invitation_token"]
    assert 16 <= len(token) <= 256
    assert created.headers["cache-control"] == "no-store"
    job = created.json()["data"]
    assert set(job) == _JOB_KEYS
    assert job["kind"] == "member_invitation" and job["status"] == "succeeded"
    assert (job["processed"], job["succeeded"], job["failed"]) == (1, 1, 0)
    invitation_id = job["resource"]["id"]
    assert job["resource"]["url"] == f"/api/v1/members/invitations/{invitation_id}"
    assert job["status_url"] == f"/api/v1/jobs/{job['id']}"
    assert _invitation_count(db_engine) == 1

    # GET /jobs/{id} 返回真实 Job：与发放响应同形、ETag 可续、URL 真实可读
    job_read = client.get(job["status_url"])
    assert job_read.status_code == 200, job_read.text
    assert job_read.json()["data"] == job
    assert job_read.headers["etag"] == '"1"'
    detail = client.get(job["resource"]["url"])
    assert detail.status_code == 200, detail.text
    detail_data = detail.json()["data"]
    assert detail_data["email_masked"] == "j***@example.com"
    assert "juniper.wang@example.com" not in detail.text
    assert token not in detail.text

    # accept 新用户 → 201 active（SM02 激活唯一合法边）+ 角色绑定同事务
    client.cookies.clear()
    accepted = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": token,
            "login_name": "newbie",
            "new_password": "set-by-invitee-1",
        },
        headers=_ORIGIN,
    )
    assert accepted.status_code == 201, accepted.text
    member = accepted.json()["data"]
    assert set(member) == _MEMBER_VIEW_KEYS
    assert member["status"] == "active" and member["role_ids"] == [role_id]
    assert member["version"] == 2
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("active", 2, 2)
    assert _invitation_row(db_engine, tenant["id"], invitation_id)["consumed_at"] is not None
    with db_engine.connect() as conn:
        stored_hash = conn.execute(
            text(
                "SELECT password_hash FROM users u JOIN memberships m ON m.user_id=u.id"
                " WHERE m.tenant_id=UNHEX(REPLACE(:t,'-','')) AND m.id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"t": tenant["id"], "i": member["id"]},
        ).scalar_one()
    assert stored_hash.startswith("$argon2")
    assert sec.verify_password(stored_hash, "set-by-invitee-1")

    # 重放 → 409（L3 rowcount=0 定性已消费，不重发成员）
    replay = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": token,
            "login_name": "newbie",
            "new_password": "second-accept-pass-2",
        },
        headers=_ORIGIN,
    )
    assert replay.status_code == 409, replay.text
    assert replay.json()["error"]["message"] == "邀请已被使用"
    assert _invitation_count(db_engine) == 1  # 不产生第二条邀请/成员

    # 过期 → 410 TOKEN_EXPIRED（与重放 409 分开报）
    expired_token = "expired-accept-token-0123456789"
    _seed_expired_invitation(db_engine, tenant["id"], token=expired_token)
    expired = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": expired_token,
            "login_name": "latecomer",
            "new_password": "too-late-to-join-1",
        },
        headers=_ORIGIN,
    )
    assert expired.status_code == 410, expired.text
    assert expired.json()["error"]["code"] == "TOKEN_EXPIRED"


# ---- AC02.02：已存在 user 拒改密 + 本人归属证明（契约明文） ----


def test_ac0202_invitation_existing_user_proof_refuses_password_override(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, csrf = _m_session(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="adminx",
        codes=("members.invite",),
    )
    existing = make_user(
        email_normalized="carol@synth.cn",
        password_hash=sec.hash_password("carol-original-pass-1"),
    )
    created = _invite(client, csrf, email="carol@synth.cn", login_name="carolw")
    assert created.status_code == 202, created.text
    token = created.json()["invitation_token"]
    invitation_id = created.json()["data"]["resource"]["id"]

    # 1) 携 new_password 一律 422——归属证明正确也不写入（防邀请覆盖全局密码）
    overwrite = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": token,
            "login_name": "carolw",
            "new_password": "hijacked-by-invite-1",
            "current_password": "carol-original-pass-1",
        },
        headers=_ORIGIN,
    )
    assert overwrite.status_code == 422, overwrite.text
    assert overwrite.json()["error"]["message"] == "已存在用户不能通过邀请修改密码"
    assert _invitation_row(db_engine, tenant["id"], invitation_id)["consumed_at"] is None

    # 2) 缺失归属证明 → 401（不绑定、不消费）
    missing = client.post(
        "/api/v1/invitations/accept",
        json={"invitation_token": token, "login_name": "carolw"},
        headers=_ORIGIN,
    )
    assert missing.status_code == 401, missing.text
    assert missing.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert _invitation_row(db_engine, tenant["id"], invitation_id)["consumed_at"] is None

    # 3) 归属证明错误 → 401（同样不消费）
    wrong = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": token,
            "login_name": "carolw",
            "current_password": "wrong-password-99",
        },
        headers=_ORIGIN,
    )
    assert wrong.status_code == 401, wrong.text
    assert wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert _invitation_row(db_engine, tenant["id"], invitation_id)["consumed_at"] is None

    # 4) 正确归属证明 → 201 绑定，密码哈希逐字节不变
    bound = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": token,
            "login_name": "carolw",
            "current_password": "carol-original-pass-1",
        },
        headers=_ORIGIN,
    )
    assert bound.status_code == 201, bound.text
    member = bound.json()["data"]
    assert member["status"] == "active"
    assert _invitation_row(db_engine, tenant["id"], invitation_id)["consumed_at"] is not None
    with db_engine.connect() as conn:
        user_id, stored_hash = conn.execute(
            text(
                "SELECT"
                " LOWER(CONCAT_WS('-',SUBSTR(HEX(m.user_id),1,8),SUBSTR(HEX(m.user_id),9,4),"
                "SUBSTR(HEX(m.user_id),13,4),SUBSTR(HEX(m.user_id),17,4),"
                "SUBSTR(HEX(m.user_id),21))),u.password_hash"
                " FROM memberships m JOIN users u ON u.id=m.user_id"
                " WHERE m.tenant_id=UNHEX(REPLACE(:t,'-','')) AND m.id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"t": tenant["id"], "i": member["id"]},
        ).one()
    assert user_id == existing["id"]
    assert stored_hash == existing["password_hash"]  # 逐字节未变
    assert sec.verify_password(stored_hash, "carol-original-pass-1")
    assert not sec.verify_password(stored_hash, "hijacked-by-invite-1")


# ---- AC03.01：授权天花板三处（角色创建/角色修改、成员改权、邀请发放） ----


def test_ac0301_authorization_ceiling_in_three_places(
    client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
):
    tenant, csrf = _m_session(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="granter",
        codes=(
            "roles.read",
            "roles.create",
            "roles.update",
            "members.invite",
            "members.update",
        ),
    )
    headers = _write_headers(csrf)
    overflow_detail = [{"field": "permission_codes", "reason": "support.approve"}]

    # 天花板①：角色创建——塞进操作者没有的码 → 403 且零创建
    denied_role = client.post(
        "/api/v1/roles",
        json={"name": "越权角色", "permission_codes": ["support.approve"]},
        headers=headers,
    )
    assert denied_role.status_code == 403, denied_role.text
    err = denied_role.json()["error"]
    assert err["code"] == "FORBIDDEN"
    assert err["message"] == "不能授予自己没有的权限"
    assert err["details"] == overflow_detail
    listed = client.get("/api/v1/roles")
    assert listed.status_code == 200
    assert len(listed.json()["data"]) == 1  # 只剩操作者自己的种子角色

    # 窗内（自己持有的码）放行 → 201
    created = client.post(
        "/api/v1/roles",
        json={"name": "合规角色", "permission_codes": ["roles.create"]},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    ok_role_id = created.json()["data"]["id"]
    assert created.headers["etag"] == '"1"'

    # 天花板②：角色修改——整包提交含越权码 → 403，权限集保持原样
    denied_patch = client.patch(
        f"/api/v1/roles/{ok_role_id}",
        json={"permission_codes": ["roles.create", "support.approve"]},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert denied_patch.status_code == 403, denied_patch.text
    assert denied_patch.json()["error"]["details"] == overflow_detail
    reread = client.get(f"/api/v1/roles/{ok_role_id}")
    assert reread.status_code == 200
    assert reread.json()["data"]["permission_codes"] == ["roles.create"]
    assert reread.json()["data"]["version"] == 1

    # 天花板③a：成员改权——绑定带越权码的角色 → 403，member_roles 零写入
    high_role = _seed_role(db_engine, tenant["id"], "高权角色", codes=("support.approve",))
    target = make_membership(
        tenant_id=tenant["id"], login_name="target-m", status="active"
    )
    denied_member = client.patch(
        f"/api/v1/members/{target['id']}",
        json={"role_ids": [high_role]},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert denied_member.status_code == 403, denied_member.text
    assert denied_member.json()["error"]["message"] == "不能授予自己没有的权限"
    assert denied_member.json()["error"]["details"] == overflow_detail
    assert _bound_role_ids(db_engine, tenant["id"], target["id"]) == []
    assert _member_row(db_engine, tenant["id"], target["id"]) == ("active", 1, 1)
    # 窗内角色放行
    allowed_member = client.patch(
        f"/api/v1/members/{target['id']}",
        json={"role_ids": [ok_role_id]},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert allowed_member.status_code == 200, allowed_member.text
    assert _bound_role_ids(db_engine, tenant["id"], target["id"]) == [ok_role_id]

    # 天花板③b：邀请发放——高权角色不得经邀请发出 → 403 且零邀请行
    denied_invite = _invite(client, csrf, login_name="hiptarget", role_ids=(high_role,))
    assert denied_invite.status_code == 403, denied_invite.text
    assert denied_invite.json()["error"]["message"] == "不能授予自己没有的权限"
    assert _invitation_count(db_engine) == 0
    allowed_invite = _invite(client, csrf, login_name="oktarget", role_ids=(ok_role_id,))
    assert allowed_invite.status_code == 202, allowed_invite.text
    assert _invitation_count(db_engine) == 1


# ---- AC03.02 子范围：resource-grants 越租户统一 404 且零落库（O9） ----


def test_ac0302_resource_grants_cross_tenant_rejected_404(
    client, db_engine, make_tenant, make_user, make_membership, make_organization,
    mfa_keyring,
):
    from app.modules.identity.services import roles as role_svc

    tenant, csrf = _m_session(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="grantmgr",
        codes=("resource_grants.create", "resource_grants.delete"),
    )
    headers = _write_headers(csrf)
    member = make_membership(tenant_id=tenant["id"], status="active")
    org = make_organization(tenant_id=tenant["id"], name="被授权组织", parent_id=None)
    foreign_tenant = make_tenant()
    foreign_member = make_membership(tenant_id=foreign_tenant["id"], status="active")
    foreign_org = make_organization(
        tenant_id=foreign_tenant["id"], name="别家组织", parent_id=None
    )

    def _grant(subject_type, subject_id, resource_type, resource_id):
        return client.post(
            "/api/v1/resource-grants",
            json={
                "subject_type": subject_type,
                "subject_id": subject_id,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "actions": ["read"],
                "expires_at": None,
            },
            headers=headers,
        )

    # 同租户双侧 → 201
    ok = _grant("member", member["id"], "organization", org["id"])
    assert ok.status_code == 201, ok.text
    grant_id = ok.json()["data"]["id"]
    assert ok.headers["location"] == f"/api/v1/resource-grants/{grant_id}"

    # 越租户 subject/resource 一律 404（存在性合并防枚举），拒绝不落库
    for subject_type, subject_id, resource_type, resource_id in (
        ("member", foreign_member["id"], "organization", org["id"]),
        ("organization", foreign_org["id"], "member", member["id"]),
        ("member", member["id"], "organization", foreign_org["id"]),
        ("organization", org["id"], "member", foreign_member["id"]),
    ):
        denied = _grant(subject_type, subject_id, resource_type, resource_id)
        assert denied.status_code == 404, denied.text
        assert denied.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    with db_engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM resource_grants")).scalar_one() == 1

    # 他租户已存在的 grant 对本租户 DELETE → 404（rowcount 按租户收口），行保留
    foreign_grant = role_svc.create_resource_grant(
        foreign_tenant["id"],
        subject_type="member",
        subject_id=foreign_member["id"],
        resource_type="organization",
        resource_id=foreign_org["id"],
        actions=["read"],
        expires_at=None,
    )
    cross_delete = client.delete(
        f"/api/v1/resource-grants/{foreign_grant['id']}", headers=headers
    )
    assert cross_delete.status_code == 404, cross_delete.text
    with db_engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM resource_grants")).scalar_one() == 2

    # 本人撤销本租户 grant → 204；再撤（rowcount=0）→ 404
    mine = client.delete(f"/api/v1/resource-grants/{grant_id}", headers=headers)
    assert mine.status_code == 204, mine.text
    again = client.delete(f"/api/v1/resource-grants/{grant_id}", headers=headers)
    assert again.status_code == 404, again.text


# ---- P 面租户 CRUD + M/P 凭据互斥（DEC11/SM01） ----


def test_p_tenant_crud_and_m_p_credential_mutual_exclusion(
    client, db_engine, make_tenant, make_user, mfa_keyring, seeded_platform_admin_role
):
    csrf = _p_login(client, "ops-crud@synth.cn", "Passw0rd!123")
    headers = _write_headers(csrf)

    created = client.post(
        "/api/v1/tenants", json=_tenant_payload(code="acme-crud"), headers=headers
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    tenant_id = data["id"]
    assert set(data) == {
        "id",
        "code",
        "name",
        "description",
        "status",
        "timezone",
        "expires_at",
        "version",
    }
    assert created.headers["location"] == f"/api/v1/tenants/{tenant_id}"
    assert created.headers["etag"] == '"1"'

    got = client.get(f"/api/v1/tenants/{tenant_id}")
    assert got.status_code == 200, got.text
    assert got.headers["etag"] == '"1"'

    # If-Match：缺头 428、白名单外字段 422、CAS 成功 v2、陈旧版本 409
    missing = client.patch(
        f"/api/v1/tenants/{tenant_id}", json={"name": "无 If-Match"}, headers=headers
    )
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"
    extra = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"code": "hacked"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert extra.status_code == 422, extra.text
    assert extra.json()["error"]["code"] == "VALIDATION_FAILED"
    patched = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"name": "ACME 改名", "description": "验收备注"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["data"]["version"] == 2
    assert patched.json()["data"]["description"] == "验收备注"
    assert patched.headers["etag"] == '"2"'
    stale = client.patch(
        f"/api/v1/tenants/{tenant_id}",
        json={"name": "陈旧版本"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    # 凭据互斥①：P Cookie 打 M 端点 → 401（M 只认 wa_session）
    p_on_m = client.get("/api/v1/members")
    assert p_on_m.status_code == 401, p_on_m.text
    assert p_on_m.json()["error"]["code"] == "AUTH_REQUIRED"

    # 凭据互斥②：换 M 会话后 P Cookie 已弃，M Cookie 打 P 端点 → 401
    client.cookies.clear()
    _m_session(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="mreader",
        codes=("members.read",),
    )
    m_on_p = client.get("/api/v1/tenants")
    assert m_on_p.status_code == 401, m_on_p.text
    assert m_on_p.json()["error"]["code"] == "AUTH_REQUIRED"
    # 同一 M 会话在 M 面正常工作（互斥是分端点识别，不是会话失效）
    m_own = client.get("/api/v1/members")
    assert m_own.status_code == 200, m_own.text


# ---- AC03.01 回归：零权成员 PATCH 自己 role_ids → 403（自提权链 HIGH-1） ----


def test_ac0301_zero_permission_member_cannot_self_elevate(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, csrf = _m_session(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="bystander",
        codes=(),
    )
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    own_member_id = me.json()["data"]["member"]["id"]
    assert me.json()["data"]["permissions"] == []

    # 带权限码的角色：零权成员试图绑到自己身上 → 权限门前 403，零写入
    coded_role = _seed_role(
        db_engine, tenant["id"], "带码角色", codes=("members.update",)
    )
    self_elevate = client.patch(
        f"/api/v1/members/{own_member_id}",
        json={"role_ids": [coded_role]},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert self_elevate.status_code == 403, self_elevate.text
    assert self_elevate.json()["error"] == {
        "code": "FORBIDDEN",
        "message": "权限不足",
        "details": None,
    }
    assert _bound_role_ids(db_engine, tenant["id"], own_member_id) == []
    assert _member_row(db_engine, tenant["id"], own_member_id) == ("active", 1, 1)

    # 改权面之外也一样：同会话读成员列表同样 403（门在端点级）
    listed = client.get("/api/v1/members")
    assert listed.status_code == 403, listed.text

    # 菜单可见 ≠ API 授权（AC03.01"只改菜单不等于赋予 API 权限"）：
    # 无权限码菜单对零权会话恒可见，但成员 API 仍 403
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO menus (id, created_at, updated_at, version, code, parent_code,"
                " route_name, permission_code, sort)"
                " VALUES (UNHEX(REPLACE(UUID(),'-','')), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6),"
                " 1, 'members-nav', NULL, 'MembersNav', NULL, 10)"
            )
        )
    menus = client.get("/api/v1/menus")
    assert menus.status_code == 200, menus.text
    assert any(row["code"] == "members-nav" for row in menus.json()["data"])
    still_denied = client.get("/api/v1/members")
    assert still_denied.status_code == 403, still_denied.text
