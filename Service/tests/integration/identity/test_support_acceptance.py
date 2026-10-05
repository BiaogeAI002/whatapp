"""AC03.03 S 面验收矩阵（T02-P4 支持访问：申请→批准→换会话→S 只读→退出 全链路）。

断言清单以 docs/quality/ACCEPTANCE.md 的 AC03.03 行为准（P 未获 grant、获批换 S、
P 会话/租户 grant 到期、S 试图写消息 → 未批准/过期拒绝、S 仅明确资源只读、
不创建假的 M），并覆盖 P4 计划 Task 5 收尾清单，全部经 HTTP 路由取证、数据虚构：
- 全链路：P 申请（未批准零支持身份，伪造 grant 换会话 404）→ M 待办可见 →
  自批 403（零写入）→ 同事批准（动作+范围双子集收窄、If-Match CAS）→ P 换 S 会话
  （201+独立 Cookie+三重绑定/主体同一性落库断言、换会话不新建 M 身份）→
  S 只读（resource_scope 行级过滤 + 脱敏键集精确 + 联系方式类缺席、动作子集
  越权 403）→ S 退出 204 → 退出后读 401（服务端吊销，非仅清 Cookie）；
- 失效族：grant 撤销/过期后换会话 403 且既有 S 会话读失效（DB 惰性置 expired）；
  P 会话撤销同 kill（三重绑定第二腿）；越子集 422 details 逐码且零新增 grant；
- 默认拒绝与只读保证：未注册动作 403 双层（注册表 403 + 未挂载路径 404）、
  S 写端点拒绝（读路径 POST 405、业务写端点 S Cookie 401 零写入）；
- M/P/S 三 Cookie audience 互斥矩阵（3×3：本面 200、异面 401）；
- 他人 grant 借换 403（主体同一性回归，文案与撤销同口径不可枚举）。
download/socket ticket 票证本体属 T12 拟建，不在本矩阵；S WebSocket 属 T12/EVENTS。
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy import text as sql_text
from support_fixtures import m_login as _m_login
from support_fixtures import p_login as _p_login

from app import db
from app.modules.identity import security as sec
from app.modules.identity.models import (
    Membership,
    Organization,
    PlatformSession,
    SupportAccessGrant,
    SupportAccessRequest,
    SupportSession,
)
from app.modules.identity.services import support_registry

_ORIGIN = {"Origin": "http://testserver"}
_S_COOKIE = "wa_support_session"
_PASSWORD = "correct-password-123"
# S 面脱敏投影键集（与 test_support_registry 同口径）：写侧 version 与联系方式类
# 字段在 S 响应结构性缺席——验收要证明"脱敏缺席"而非仅状态码
_S_MEMBER_KEYS = {"id", "display_name", "organization_id", "status", "role_ids"}
_S_ORG_KEYS = {"id", "name", "parent_id", "kind", "enabled"}
_SENSITIVE_KEYS = (
    "contact_phone",
    "contact_phone_masked",
    "contact_phone_ciphertext",
    "login_name",
    "email",
    "user_id",
    "tenant_id",
    "authz_version",
    "version",
)
# 双层默认拒绝文案：注册表腿与会话腿同码不同文，用例据此证明两层各自生效
_REGISTRY_MISS_MSG = "只读能力未开放"
_ACTION_MISS_MSG = "当前授权范围不含该操作"
# 主体同一性：他人借换与撤销/过期 grant 同文案——归属不可经错误消息枚举
_BORROW_MSG = "支持授权已失效"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _future_iso() -> str:
    """申请/批准载荷的 grant 到期时刻：动态未来值（与文件内 +8h 种子先例同宽）。
    硬编码日历日期会随时间推移变成已过期授权，exchange 端判"支持授权已失效"
    （2026-10-05 main CI 红的根因，本函数替换全部硬编码点）。"""
    return (_now() + timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_headers(csrf: str, **extra: str) -> dict[str, str]:
    return {"Origin": "http://testserver", "X-CSRF-Token": csrf, **extra}


def _token(client, name: str) -> str:
    token = client.cookies.get(name)
    assert token, f"缺少 {name} Cookie"
    return token


def _p_session_id(client) -> str:
    """当前 P Cookie 对应的 platform_sessions 行 id——S 三重绑定的第二腿。"""
    token = client.cookies.get("wa_platform_session")
    assert token
    with db.session() as session:
        return str(
            session.execute(
                select(PlatformSession.id).where(
                    PlatformSession.token_hash == sec.token_hash(token)
                )
            ).scalar_one()
        )


def _session_row(support_session_id: str) -> SupportSession:
    with db.session() as session:
        row = session.execute(
            select(SupportSession).where(SupportSession.id == support_session_id)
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


def _count(model, tenant_id: str) -> int:
    with db.session() as session:
        return int(
            session.execute(
                select(func.count()).select_from(model).where(model.tenant_id == tenant_id)
            ).scalar_one()
        )


def _issue(client, tenant_id: str, grant_id: str, csrf: str):
    return client.post(
        f"/api/v1/tenants/{tenant_id}/support-sessions",
        json={"grant_id": grant_id},
        headers=_write_headers(csrf),
    )


# ---- 全链路：申请→自批拒绝→同事批准（双子集）→换会话→S 只读→退出 ----


def test_ac0303_full_chain_apply_approve_exchange_scope_read_and_logout(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_organization,
    make_membership,
    mfa_keyring,
):
    p_csrf, _, p_member_id, _ = _p_login(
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
        contact_phone_ciphertext="cipher-合成-15000000000",
    )
    make_membership(
        tenant_id=tenant["id"], organization_id=org_out["id"], display_name="范围外成员"
    )
    make_membership(
        tenant_id=tenant["id"], organization_id=None, display_name="无组织成员"
    )

    # P 提交申请：动作三选二+范围双组织——批准面将收窄，子集语义两维都验
    payload = {
        "reason": "验收全链路-合成",
        "requested_actions": ["members.read", "organizations.read", "messages.read"],
        "requested_resource_scope": {
            "organization_ids": [org_in["id"], org_out["id"]]
        },
        "expires_at": _future_iso(),
    }
    created = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json=payload,
        headers=_write_headers(p_csrf),
    )
    assert created.status_code == 201, created.text
    request_id = created.json()["data"]["id"]
    assert created.json()["data"]["decision"] == "pending"
    # AC"P 未获 grant"：批准前无 grant 可换——伪造 grant id 换会话 404，零支持身份
    ghost = _issue(client, tenant["id"], str(uuid.uuid4()), p_csrf)
    assert ghost.status_code == 404, ghost.text
    assert _count(SupportSession, tenant["id"]) == 0

    # 同事 M（与申请者不同自然人——自批 403 腿在 test_self_approval 用例单独钉）持批准码登录
    _, m_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve", "support.requests.read"),
        tenant=tenant,
    )
    # 待办可见：本租户 pending 恰是这条申请
    todo = client.get("/api/v1/support-access-requests")
    assert todo.status_code == 200, todo.text
    assert [item["id"] for item in todo.json()["data"]] == [request_id]

    # 同事批准（非自批）：动作丢 messages.read、范围只留 org_in——双子集收窄
    approved = client.post(
        f"/api/v1/support-access-requests/{request_id}/approve",
        json={
            "allowed_actions": ["members.read", "organizations.read"],
            "resource_scope": {"organization_ids": [org_in["id"]]},
            "expires_at": _future_iso(),
        },
        headers=_write_headers(m_csrf, **{"If-Match": '"1"'}),
    )
    assert approved.status_code == 201, approved.text
    grant = approved.json()["data"]
    assert approved.headers["Location"].endswith(
        f"/support-access-grants/{grant['id']}"
    )
    row = _request_row(tenant["id"], request_id)
    assert row.decision == "approved"
    assert row.grant_id == grant["id"]  # O10：批准后申请行指向新建 grant
    assert row.version == 2  # If-Match CAS 消耗：v1 → v2
    stored = _grant_row(tenant["id"], grant["id"])
    assert stored.allowed_actions == ["members.read", "organizations.read"]
    assert stored.resource_scope == {"organization_ids": [org_in["id"]]}
    assert stored.support_user_id == p_member_id  # 按人批准：被支持者=申请的 P 本人

    # 换会话前锚定 M 身份计数：签发 S 不得凭空造出假的 M（AC"不创建假的 M"）
    memberships_before = _count(Membership, tenant["id"])
    issued = _issue(client, tenant["id"], grant["id"], p_csrf)
    assert issued.status_code == 201, issued.text
    data = issued.json()["data"]
    s_token = _token(client, _S_COOKIE)
    # 三重绑定落库：grant + 当前 P 会话 + 租户；token 只存 sha256 不落明文
    s_row = _session_row(data["support_session_id"])
    assert s_row.grant_id == grant["id"]
    assert s_row.platform_session_id == _p_session_id(client)
    assert s_row.tenant_id == tenant["id"]
    assert s_row.token_hash == sec.token_hash(s_token)
    assert s_row.status == "active"
    # 换会话只写 support_sessions：M 面 membership 计数不变（S 不冒充成员）
    assert _count(Membership, tenant["id"]) == memberships_before

    # S 只读 members：范围过滤（org_in 内才有）+ 脱敏键集精确 + 联系方式类缺席
    members = client.get("/api/v1/support/members")
    assert members.status_code == 200, members.text
    body = members.json()
    assert [m["id"] for m in body["data"]] == [member_in["id"]]
    row_keys = set(body["data"][0])
    assert row_keys == _S_MEMBER_KEYS
    for key in _SENSITIVE_KEYS:
        assert key not in body["data"][0], f"S 响应不得含 {key}"

    # S 只读 organizations：同 scope（不级联子树——org_out 是子组织也不出现）
    orgs = client.get("/api/v1/support/organizations")
    assert orgs.status_code == 200, orgs.text
    assert [o["id"] for o in orgs.json()["data"]] == [org_in["id"]]
    assert set(orgs.json()["data"][0]) == _S_ORG_KEYS

    # S 退出自身：CSRF+Origin 齐 → 204；手动塞回旧 Cookie 证服务端已吊销（非仅清 Cookie）
    s_csrf = client.get("/api/v1/support-auth/csrf").json()["data"]["token"]
    left = client.delete(
        f"/api/v1/support-sessions/{data['support_session_id']}",
        headers=_write_headers(s_csrf),
    )
    assert left.status_code == 204, left.text
    assert _session_row(data["support_session_id"]).status == "revoked"
    client.cookies.clear()
    client.cookies.set(_S_COOKIE, s_token)
    after = client.get("/api/v1/support/members")
    assert after.status_code == 401, after.text
    assert after.json()["error"]["code"] == "AUTH_REQUIRED"


# ---- 失效族：撤销/过期 grant 换会话 403 + 既有 S 会话读失效；P 会话腿 ----


def test_ac0303_grant_revoked_or_expired_denies_exchange_and_kills_live_s_session(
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
    p_csrf, _, p_member_id, _ = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    p_token = _token(client, "wa_platform_session")
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="撤销对照组织")
    make_membership(tenant_id=tenant["id"], organization_id=org["id"], display_name="成员")
    scope = f'{{"organization_ids": ["{org["id"]}"]}}'

    # 正对照：有效 grant 换会话成功且 S 可读——证明后续 403/401 来自失效而非环境
    live = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        allowed_actions=["members.read"],
        resource_scope=scope,
        expires_at=_now() + timedelta(hours=8),
    )
    ok = _issue(client, tenant["id"], live["id"], p_csrf)
    assert ok.status_code == 201, ok.text
    live_sid = ok.json()["data"]["support_session_id"]
    live_token = client.cookies.get(_S_COOKIE)
    assert client.get("/api/v1/support/members").status_code == 200

    # M 撤销 grant → 204（软删置位）；P 再换会话 403；既有 S 会话读立即失效
    _, m_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve",),
        tenant=tenant,
    )
    revoked = client.delete(
        f"/api/v1/support-access-grants/{live['id']}",
        headers=_write_headers(m_csrf),
    )
    assert revoked.status_code == 204, revoked.text
    assert _grant_row(tenant["id"], live["id"]).revoked_at is not None
    again = _issue(client, tenant["id"], live["id"], p_csrf)
    assert again.status_code == 403, again.text
    assert again.json()["error"]["code"] == "FORBIDDEN"
    assert _count(SupportSession, tenant["id"]) == 1  # 失效授权零新增签发
    # 手动塞回 S Cookie：证读侧逐请求重验 grant，服务端已将会话惰性置 expired
    client.cookies.clear()
    client.cookies.set(_S_COOKIE, live_token)
    dead = client.get("/api/v1/support/members")
    assert dead.status_code == 401, dead.text
    assert _session_row(live_sid).status == "expired"

    # 隔离 S Cookie 清掉了 P Cookie——恢复 P 会话继续换会话面断言
    client.cookies.clear()
    client.cookies.set("wa_platform_session", p_token)

    # 过期 grant 同口径：换会话 403 零签发（AC"租户 grant 到期"）
    expired = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        allowed_actions=["members.read"],
        resource_scope=scope,
        expires_at=_now() - timedelta(minutes=5),
    )
    denied = _issue(client, tenant["id"], expired["id"], p_csrf)
    assert denied.status_code == 403, denied.text
    assert _count(SupportSession, tenant["id"]) == 1

    # P 会话撤销（三重绑定第二腿）：既有 S 会话读同 kill——S 不替 P 续命
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "UPDATE platform_sessions SET status='revoked'"
                " WHERE id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"i": _p_session_id(client)},
        )
    p_dead = client.get("/api/v1/support/members")
    assert p_dead.status_code == 401, p_dead.text
    assert _session_row(live_sid).status == "expired"


# ---- 自批 403 + 越子集 422（零写入后仍可被同事批准的 pending 基线） ----


def test_ac0303_self_approval_403_and_out_of_subset_422(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    # 同一自然人持 P+M 两面：申请者与批准人同 user 即拒（自批按自然人比对）
    p_csrf, shared_user, p_member_id, shared_secret = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    _, self_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve", "support.requests.read"),
        tenant=tenant,
        user=shared_user,
        secret=shared_secret,
    )
    created = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json={
            "reason": "自批与子集防线-合成",
            "requested_actions": ["members.read"],
            "requested_resource_scope": {"connection_ids": ["c1"]},
            "expires_at": _future_iso(),
        },
        headers=_write_headers(p_csrf),
    )
    assert created.status_code == 201, created.text
    request_id = created.json()["data"]["id"]
    approve_url = f"/api/v1/support-access-requests/{request_id}/approve"
    approve_body = {
        "allowed_actions": ["members.read"],
        "resource_scope": {"connection_ids": ["c1"]},
        "expires_at": _future_iso(),
    }

    # 自批 403：零 grant、decision 不动（自我授权防线不是全员拒绝——下面同事可批）
    self_ok = client.post(
        approve_url, json=approve_body, headers=_write_headers(self_csrf, **{"If-Match": '"1"'})
    )
    assert self_ok.status_code == 403, self_ok.text
    assert self_ok.json()["error"]["code"] == "FORBIDDEN"
    assert _count(SupportAccessGrant, tenant["id"]) == 0

    # 同事 M（另一自然人）持批准码：越子集两维各 422，details 逐码，全程零新增 grant
    _, peer_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve",),
        tenant=tenant,
    )
    action_violation = client.post(
        approve_url,
        json={**approve_body, "allowed_actions": ["members.read", "messages.read"]},
        headers=_write_headers(peer_csrf, **{"If-Match": '"1"'}),
    )
    assert action_violation.status_code == 422, action_violation.text
    err = action_violation.json()["error"]
    assert err["code"] == "VALIDATION_FAILED"
    assert err["details"] == [{"field": "allowed_actions", "reason": "messages.read"}]
    scope_violation = client.post(
        approve_url,
        json={**approve_body, "resource_scope": {"connection_ids": ["c1", "c2"]}},
        headers=_write_headers(peer_csrf, **{"If-Match": '"1"'}),
    )
    assert scope_violation.status_code == 422, scope_violation.text
    assert scope_violation.json()["error"]["details"] == [
        {"field": "resource_scope", "reason": "c2"}
    ]
    # 越子集拒绝不消耗版本：申请仍 pending/v1、零 grant（无半批准状态）
    row = _request_row(tenant["id"], request_id)
    assert (row.decision, row.version, row.grant_id) == ("pending", 1, None)
    assert _count(SupportAccessGrant, tenant["id"]) == 0


# ---- 默认拒绝双层 + S 写端点拒绝 ----


def test_ac0303_unregistered_action_dual_layer_and_s_write_rejection(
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
    p_csrf, _, p_member_id, _ = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="默认拒绝对照组织")
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        allowed_actions=["members.read"],
        resource_scope=f'{{"organization_ids": ["{org["id"]}"]}}',
        expires_at=_now() + timedelta(hours=8),
    )
    issued = _issue(client, tenant["id"], grant["id"], p_csrf)
    assert issued.status_code == 201, issued.text

    # 路由层：未挂载路径 404——请求根本到不了注册表判定
    unmounted = client.get("/api/v1/support/messages")
    assert unmounted.status_code == 404, unmounted.text
    assert unmounted.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    # 注册表层：路由仍挂载、条目被撤 → 403 固定文案——放行依据是注册表而非路由存在
    monkeypatch.delitem(support_registry.SUPPORT_ROUTE_REGISTRY, "members.read")
    delisted = client.get("/api/v1/support/members")
    assert delisted.status_code == 403, delisted.text
    assert delisted.json()["error"]["message"] == _REGISTRY_MISS_MSG

    # 会话层：注册表已登记但 grant 没批 organizations.read → 403 另一文案
    action_miss = client.get("/api/v1/support/organizations")
    assert action_miss.status_code == 403, action_miss.text
    assert action_miss.json()["error"]["message"] == _ACTION_MISS_MSG

    # S 写端点拒绝①：注册表读路径只挂 GET——S 携自身会话 POST 也是 405（方法层）
    read_post = client.post("/api/v1/support/members", json={})
    assert read_post.status_code == 405, read_post.text
    assert read_post.json()["error"]["code"] == "METHOD_NOT_ALLOWED"

    # S 写端点拒绝②：业务写端点只认 M Cookie——S Cookie 换不出写身份，且零写入
    orgs_before = _count_orgs(tenant["id"])
    write = client.post(
        "/api/v1/organizations",
        json={"name": "S不该建的组织", "kind": "department"},
        headers=_write_headers("irrelevant-csrf"),
    )
    assert write.status_code == 401, write.text
    assert write.json()["error"]["code"] == "AUTH_REQUIRED"
    assert _count_orgs(tenant["id"]) == orgs_before


def _count_orgs(tenant_id: str) -> int:
    return _count(Organization, tenant_id)


# ---- M/P/S 三 Cookie audience 互斥矩阵（3×3：本面 200、异面 401） ----


def test_ac0303_m_p_s_cookie_audience_mutual_exclusion_matrix(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, _, p_member_id, _ = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        allowed_actions=["members.read"],
        resource_scope='{"connection_ids": ["c1"]}',
        expires_at=_now() + timedelta(hours=8),
    )
    issued = _issue(client, tenant["id"], grant["id"], p_csrf)
    assert issued.status_code == 201, issued.text
    p_token = _token(client, "wa_platform_session")
    s_token = _token(client, _S_COOKIE)
    _, m_csrf, _, _ = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("support.approve", "support.requests.read"),
        tenant=tenant,
    )
    m_token = _token(client, "wa_session")

    # 三个面各取一枚"本面 200"的只读端点作矩阵探针（GET 免 CSRF）
    m_probe = "/api/v1/support-access-requests"
    p_probe = f"/api/v1/tenants/{tenant['id']}/support-access-requests"
    s_probe = "/api/v1/support-auth/csrf"
    matrix = {
        "wa_session": (m_token, m_probe),
        "wa_platform_session": (p_token, p_probe),
        _S_COOKIE: (s_token, s_probe),
    }
    # 3×3 逐格：每枚 Cookie 打本面 200（对角线）、打两枚异面 401——坏一格即红
    for cookie_name, (token, own_probe) in matrix.items():
        client.cookies.clear()
        client.cookies.set(cookie_name, token)
        own = client.get(own_probe)
        assert own.status_code == 200, f"{cookie_name} 打本面 {own_probe} → {own.text}"
        for probe_name, probe in (("M", m_probe), ("P", p_probe), ("S", s_probe)):
            if probe == own_probe:
                continue
            foreign = client.get(probe)
            assert foreign.status_code == 401, (
                f"{cookie_name} 打异面 {probe_name} {probe} → {foreign.status_code}"
            )
            assert foreign.json()["error"]["code"] == "AUTH_REQUIRED"


# ---- 主体同一性回归：他人 grant 借换 403（与撤销同文案不可枚举） ----


def test_ac0303_borrowed_grant_exchange_denied_subject_identity(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    a_csrf, _, a_member_id, _ = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    a_token = _token(client, "wa_platform_session")
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=a_member_id,
        allowed_actions=["members.read"],
        resource_scope='{"connection_ids": ["c1"]}',
        expires_at=_now() + timedelta(hours=8),
    )

    # B：另一平台成员同码登录（覆盖 P Cookie）后持 A 的 grant 换会话 → 403
    b_csrf, _, b_member_id, _ = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    assert b_member_id != a_member_id
    borrowed = _issue(client, tenant["id"], grant["id"], b_csrf)
    assert borrowed.status_code == 403, borrowed.text
    err = borrowed.json()["error"]
    assert err["code"] == "FORBIDDEN"
    assert err["message"] == _BORROW_MSG  # 与撤销/过期同文案：归属不可枚举
    assert _count(SupportSession, tenant["id"]) == 0  # 借换零签发

    # 正对照：切回 A 的 Cookie 换自己的 grant → 201——403 来自主体而非 grant 无效
    client.cookies.clear()
    client.cookies.set("wa_platform_session", a_token)
    own = _issue(client, tenant["id"], grant["id"], a_csrf)
    assert own.status_code == 201, own.text
    assert _count(SupportSession, tenant["id"]) == 1
