"""S 支持会话签发/读视图/退出（F03.03 API03、SM01.session）：三重绑定与独立 Cookie。

服务层直调：签发瞬间三重绑定逐项拒绝（撤销/过期 grant 403、越租户 404、P 会话
无效 401 的 None/revoked/expired 三形态）、签发主体同一性（他人借换 grant 403
固定文案与撤销同口径、本人 201 正对照）、TTL=2 小时且不得越过 grant.expires_at
（grant 快到期时精确相等断言）、读侧重验 grant/P 会话（任一失效惰性置 expired
且视图 None）、重复退出 rowcount=0 回 401。
路由层：happy path 签发→csrf→退出全链落库精确断言（token 只存 sha256、绑定
platform_session、201 视图白名单精确键 + 独立 wa_support_session Cookie）、
platform.support.request 门 + Origin/CSRF 零写入、过期惰性失效（读 401 且
DB status='expired'）、仅自身退出（他人会话 403）、M/P/S 三 Cookie 互斥 401、
垃圾 token 401。全部虚构合成数据。
"""

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from sqlalchemy import func, select
from sqlalchemy import text as sql_text

from app import db
from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.models import (
    PlatformSession,
    SupportAccessGrant,
    SupportSession,
)
from app.modules.identity.security import hash_password
from app.modules.identity.services import support_access, support_sessions
from app.modules.identity.services.common import ServiceError, iso

_ORIGIN = {"Origin": "http://testserver"}
_S_COOKIE = "wa_support_session"
_PASSWORD = "correct-password-123"
# 对象形状 scope（契约 resource_scope object）：数组形状是历史工厂默认，过不了
# SupportSessionView DTO——本文件签发面一律给对象
_SCOPE_JSON = '{"connection_ids": ["c1"]}'
# OPENAPI-31 SupportSessionView：白名单精确键——tenant_id/platform_session_id/
# token_hash 与 grant 的 reason/approved_by 等内部列不出网
_SESSION_VIEW_KEYS = {
    "support_session_id",
    "grant_id",
    "tenant_code",
    "allowed_actions",
    "resource_scope",
    "expires_at",
}


def _error(excinfo) -> ServiceError:
    err = excinfo.value
    assert isinstance(err, ServiceError)
    return err


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _parse(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ")


def _write_headers(csrf: str, **extra: str) -> dict[str, str]:
    return {"Origin": "http://testserver", "X-CSRF-Token": csrf, **extra}


def _session_row(support_session_id: str) -> SupportSession:
    with db.session() as session:
        row = session.execute(
            select(SupportSession).where(SupportSession.id == support_session_id)
        ).scalar_one()
        session.expunge(row)
    return row


def _session_count(tenant_id: str) -> int:
    with db.session() as session:
        return int(
            session.execute(
                select(func.count())
                .select_from(SupportSession)
                .where(SupportSession.tenant_id == tenant_id)
            ).scalar_one()
        )


def _p_session_id(client) -> str:
    """当前 P Cookie 对应的 platform_sessions 行 id——签发时的三重绑定第二腿。"""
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


def _expected_s_csrf(support_session_id: str) -> str:
    return sec.csrf_token(support_session_id, Settings(app_env="test").signing_secret)


# ---- 登录夹具：P 按码种入（同 test_support_access 口径）；M 只需合法 Cookie（无角色码） ----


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
    """非管理员 M 直登（无角色码）：只给 audience 互斥用例一枚合法 wa_session。"""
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
    return client.post(
        f"/api/v1/tenants/{tenant_id}/support-sessions",
        json={"grant_id": grant_id},
        headers=_write_headers(csrf),
    )


# ---- 路由层：happy path 签发→csrf→退出全链（落库精确断言） ----


def test_issue_happy_path_csrf_and_revoke_chain(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        allowed_actions=["members.read"],
        resource_scope=_SCOPE_JSON,
        expires_at=_now() + timedelta(hours=8),
    )
    p_sid = _p_session_id(client)

    created = _issue(client, tenant["id"], grant["id"], p_csrf)
    assert created.status_code == 201, created.text
    body = created.json()
    assert set(body) == {"data", "trace_id"}
    data = body["data"]
    assert set(data) == _SESSION_VIEW_KEYS
    assert data["grant_id"] == grant["id"]
    assert data["tenant_code"] == tenant["code"]
    assert data["allowed_actions"] == ["members.read"]
    assert data["resource_scope"] == {"connection_ids": ["c1"]}
    assert created.headers["Location"].endswith(
        f"/support-sessions/{data['support_session_id']}"
    )
    s_token = client.cookies.get(_S_COOKIE)
    assert s_token  # 独立 wa_support_session Cookie 随 201 下发（S audience）

    # 落库精确断言：租户/grant/platform_session 三绑定 + token 只存 sha256 + 状态显式 active
    row = _session_row(data["support_session_id"])
    assert row.tenant_id == tenant["id"]
    assert row.grant_id == grant["id"]
    assert row.platform_session_id == p_sid
    assert row.token_hash == sec.token_hash(s_token)
    assert row.token_hash != s_token  # 库内绝不落明文令牌
    assert row.status == "active"
    assert row.version == 1
    assert data["expires_at"] == iso(row.expires_at)
    assert _session_count(tenant["id"]) == 1

    # S csrf 绑定自身会话标识（HMAC 派生与 M/P /csrf 同款，会话不同即不同值）
    csrf_resp = client.get("/api/v1/support-auth/csrf")
    assert csrf_resp.status_code == 200, csrf_resp.text
    s_body = csrf_resp.json()
    assert set(s_body) == {"data", "trace_id"}
    assert set(s_body["data"]) == {"token"}
    assert s_body["data"]["token"] == _expected_s_csrf(data["support_session_id"])

    # 退出自身：CSRF+Origin 齐 → 204，行置 revoked；撤销后视图立失效（读 401）
    left = client.delete(
        f"/api/v1/support-sessions/{data['support_session_id']}",
        headers=_write_headers(s_body["data"]["token"]),
    )
    assert left.status_code == 204, left.text
    assert _session_row(data["support_session_id"]).status == "revoked"
    client.cookies.clear()
    client.cookies.set(_S_COOKIE, s_token)  # 手动塞回：证服务端已吊销，不只是 Cookie 被清
    again = client.get("/api/v1/support-auth/csrf")
    assert again.status_code == 401, again.text
    assert again.json()["error"]["code"] == "AUTH_REQUIRED"


# ---- 路由层：签发三重绑定逐项拒绝（撤销 403 / 过期 403 / 越租户 404） ----


def test_issue_rejects_invalid_grant_states(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    revoked = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        resource_scope=_SCOPE_JSON,
        expires_at=_now() + timedelta(hours=8),
        revoked_at=_now(),
    )
    denied = _issue(client, tenant["id"], revoked["id"], p_csrf)
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "FORBIDDEN"
    assert _session_count(tenant["id"]) == 0  # 失效授权零签发

    expired = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        resource_scope=_SCOPE_JSON,
        expires_at=_now() - timedelta(minutes=5),
    )
    denied = _issue(client, tenant["id"], expired["id"], p_csrf)
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "FORBIDDEN"
    assert _session_count(tenant["id"]) == 0

    # 越租户：grant 属 B 租户、路径报 A 租户——按租户收口查询，404 防枚举、零写入
    foreign = make_tenant()
    foreign_grant = make_support_grant(
        tenant_id=foreign["id"],
        support_user_id=p_member_id,
        resource_scope=_SCOPE_JSON,
        expires_at=_now() + timedelta(hours=8),
    )
    denied = _issue(client, tenant["id"], foreign_grant["id"], p_csrf)
    assert denied.status_code == 404, denied.text
    assert denied.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert _session_count(tenant["id"]) == 0
    assert _session_count(foreign["id"]) == 0


# ---- 服务层：签发瞬间 P 会话腿三形态重验（None/revoked/expired → 401，零写入） ----


def test_issue_requires_live_p_session(
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    client,
    mfa_keyring,
):
    _p_login(client, db_engine, make_user, make_platform_membership, mfa_keyring)
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"],
        resource_scope=_SCOPE_JSON,
        expires_at=_now() + timedelta(hours=8),
    )
    p_sid = _p_session_id(client)

    # 形态 1：platform_sessions 无此行
    with db.session() as db_session:
        with pytest.raises(ServiceError) as excinfo:
            support_sessions.issue_support_session(
                db_session,
                tenant_id=tenant["id"],
                grant_id=grant["id"],
                platform_session_id=str(uuid.uuid4()),
            )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("AUTH_REQUIRED", 401)
    assert _session_count(tenant["id"]) == 0

    # 形态 2：P 会话已撤销
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "UPDATE platform_sessions SET status='revoked'"
                " WHERE id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"i": p_sid},
        )
    with db.session() as db_session:
        with pytest.raises(ServiceError) as excinfo:
            support_sessions.issue_support_session(
                db_session,
                tenant_id=tenant["id"],
                grant_id=grant["id"],
                platform_session_id=p_sid,
            )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("AUTH_REQUIRED", 401)
    assert _session_count(tenant["id"]) == 0

    # 形态 3：行仍 active 但 expires_at 已过（惰性失效由 P 读侧做，签发侧不信任状态字面）
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "UPDATE platform_sessions SET status='active', expires_at=:past"
                " WHERE id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"i": p_sid, "past": _now() - timedelta(minutes=1)},
        )
    with db.session() as db_session:
        with pytest.raises(ServiceError) as excinfo:
            support_sessions.issue_support_session(
                db_session,
                tenant_id=tenant["id"],
                grant_id=grant["id"],
                platform_session_id=p_sid,
            )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("AUTH_REQUIRED", 401)
    assert _session_count(tenant["id"]) == 0


# ---- TTL：2 小时上限，且永不超过 grant.expires_at（SM01 短时会话不续命） ----


def test_issue_ttl_never_exceeds_grant_expiry(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()

    # grant 快到期（30 分钟）：会话 expires_at 精确等于 grant.expires_at，不被 2h 抬高
    soon = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        resource_scope=_SCOPE_JSON,
        expires_at=_now() + timedelta(minutes=30),
    )
    capped = _issue(client, tenant["id"], soon["id"], p_csrf)
    assert capped.status_code == 201, capped.text
    capped_data = capped.json()["data"]
    capped_row = _session_row(capped_data["support_session_id"])
    grant_row_expire = _grant_expiry(tenant["id"], soon["id"])
    assert capped_row.expires_at == grant_row_expire
    assert capped_data["expires_at"] == iso(grant_row_expire)

    # grant 充足（8 小时）：会话只活 2 小时候选 TTL，严格早于 grant 到期
    ample = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        resource_scope=_SCOPE_JSON,
        expires_at=_now() + timedelta(hours=8),
    )
    normal = _issue(client, tenant["id"], ample["id"], p_csrf)
    assert normal.status_code == 201, normal.text
    normal_expiry = _parse(normal.json()["data"]["expires_at"])
    delta = normal_expiry - _now()
    assert delta <= timedelta(hours=2)
    assert delta > timedelta(hours=2) - timedelta(minutes=2)
    assert normal_expiry < _now() + timedelta(hours=8)


def _grant_expiry(tenant_id: str, grant_id: str) -> datetime:
    with db.session() as session:
        row = session.execute(
            select(SupportAccessGrant.expires_at).where(
                SupportAccessGrant.tenant_id == tenant_id,
                SupportAccessGrant.id == grant_id,
            )
        ).scalar_one()
    return row


# ---- 路由层：platform.support.request 门 + Origin/CSRF（零写入） ----


def test_issue_requires_gate_and_csrf(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"],
        resource_scope=_SCOPE_JSON,
        expires_at=_now() + timedelta(hours=8),
    )
    # 持旧租户门码 platform.tenant.update 而无支持换会话码：403（同申请面口径）
    legacy_csrf, _ = _p_login(
        client,
        db_engine,
        make_user,
        make_platform_membership,
        mfa_keyring,
        codes=("platform.tenant.update",),
    )
    denied = _issue(client, tenant["id"], grant["id"], legacy_csrf)
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "FORBIDDEN"
    assert _session_count(tenant["id"]) == 0

    # 持 platform.support.request 过门但缺 CSRF：403 零签发（Origin/CSRF 先于业务写）
    p_csrf, _ = _p_login(client, db_engine, make_user, make_platform_membership, mfa_keyring)
    no_csrf = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-sessions",
        json={"grant_id": grant["id"]},
        headers=_ORIGIN,
    )
    assert no_csrf.status_code == 403, no_csrf.text
    assert _session_count(tenant["id"]) == 0

    # Origin 不匹配同样 403（same_origin 拒绝跨站提交）
    bad_origin = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-sessions",
        json={"grant_id": grant["id"]},
        headers={"Origin": "http://evil.example", "X-CSRF-Token": p_csrf},
    )
    assert bad_origin.status_code == 403, bad_origin.text
    assert _session_count(tenant["id"]) == 0


def test_issue_requires_grant_subject_identity(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    # grant 按人批准（support_user_id 进审计链）：换会话的 P 必须就是被批准人本人，
    # 他人借换会让问责对象漂移（与"自批按自然人"同类防线）
    tenant = make_tenant()
    a_csrf, a_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=a_member_id,
        resource_scope=_SCOPE_JSON,
        expires_at=_now() + timedelta(hours=8),
    )
    # 正对照：本人换自己的 grant → 201
    own = _issue(client, tenant["id"], grant["id"], a_csrf)
    assert own.status_code == 201, own.text
    assert _session_count(tenant["id"]) == 1

    # B：另一平台成员持同码登录后借换 → 403，文案与撤销/过期 grant 完全同口径
    #（不区分"非本人"与"已失效"，归属不可枚举），零新增签发
    b_csrf, b_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    assert b_member_id != a_member_id
    borrowed = _issue(client, tenant["id"], grant["id"], b_csrf)
    assert borrowed.status_code == 403, borrowed.text
    err = borrowed.json()["error"]
    assert err["code"] == "FORBIDDEN"
    assert err["message"] == "支持授权已失效"
    assert _session_count(tenant["id"]) == 1


# ---- 读侧：过期惰性置 expired → 后续读 401（路由层） ----


def test_support_view_lazy_expires_on_read(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        resource_scope=_SCOPE_JSON,
        expires_at=_now() + timedelta(hours=8),
    )
    created = _issue(client, tenant["id"], grant["id"], p_csrf)
    assert created.status_code == 201, created.text
    s_id = created.json()["data"]["support_session_id"]

    # 到期（status 仍 active）：读侧发现过期即置 expired，本次起 401
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "UPDATE support_sessions SET expires_at=:past"
                " WHERE id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"i": s_id, "past": _now() - timedelta(minutes=1)},
        )
    first = client.get("/api/v1/support-auth/csrf")
    assert first.status_code == 401, first.text
    assert first.json()["error"]["code"] == "AUTH_REQUIRED"
    assert _session_row(s_id).status == "expired"

    # 已 expired 行再读仍 401（不复活旧 token，SM01）
    second = client.get("/api/v1/support-auth/csrf")
    assert second.status_code == 401, second.text
    assert _session_row(s_id).status == "expired"


# ---- 读侧：三重绑定逐请求重验——grant 撤销/过期、P 会话失效即视图失效 ----


def test_support_view_revalidates_grant_and_p_session(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    _, p_member_id = _p_login(client, db_engine, make_user, make_platform_membership, mfa_keyring)
    tenant = make_tenant()
    p_sid = _p_session_id(client)
    expires = _now() + timedelta(hours=8)
    grants = [
        make_support_grant(
            tenant_id=tenant["id"],
            support_user_id=p_member_id,
            resource_scope=_SCOPE_JSON,
            expires_at=expires,
        )
        for _ in range(3)
    ]
    issued = []
    for grant in grants:
        with db.session() as db_session:
            out = support_sessions.issue_support_session(
                db_session,
                tenant_id=tenant["id"],
                grant_id=grant["id"],
                platform_session_id=p_sid,
            )
        issued.append((grant, out["token"], out["view"]["support_session_id"]))

    # 正对照：三重绑定当下全部成立，三条会话都可读（防止重验过严误伤）
    for _, token, _sid in issued:
        assert support_sessions.support_session_view(token) is not None

    # 腿 1：grant 撤销 → 既有 S 会话读失效并惰性 expired，他会话不受牵连
    (grant_a, token_a, sid_a), (_, token_b, sid_b), (_, token_c, sid_c) = issued
    support_access.revoke_grant(tenant["id"], grant_a["id"])
    assert support_sessions.support_session_view(token_a) is None
    assert _session_row(sid_a).status == "expired"
    assert support_sessions.support_session_view(token_b) is not None
    assert _session_row(sid_b).status == "active"

    # 腿 1'：grant 过期 → 同样读失效
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "UPDATE support_access_grants SET expires_at=:past"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:g,'-',''))"
            ),
            {"t": tenant["id"], "g": grants[1]["id"], "past": _now() - timedelta(minutes=1)},
        )
    assert support_sessions.support_session_view(token_b) is None
    assert _session_row(sid_b).status == "expired"

    # 腿 2：原 P 会话撤销 → S 会话不冒充续命，读失效
    with db_engine.begin() as conn:
        conn.execute(
            sql_text(
                "UPDATE platform_sessions SET status='revoked'"
                " WHERE id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"i": p_sid},
        )
    assert support_sessions.support_session_view(token_c) is None
    assert _session_row(sid_c).status == "expired"


# ---- 退出：仅自身（他人会话 403），互不牵连；重复退出 401 ----


def test_revoke_only_own_session(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        resource_scope=_SCOPE_JSON,
        expires_at=_now() + timedelta(hours=8),
    )
    first = _issue(client, tenant["id"], grant["id"], p_csrf)
    assert first.status_code == 201, first.text
    s1_id = first.json()["data"]["support_session_id"]
    s1_token = client.cookies.get(_S_COOKIE)
    assert s1_token
    second = _issue(client, tenant["id"], grant["id"], p_csrf)
    assert second.status_code == 201, second.text
    s2_id = second.json()["data"]["support_session_id"]
    s2_token = client.cookies.get(_S_COOKIE)
    assert s2_token and s2_token != s1_token

    # 会话 2 持自身有效 CSRF 退出会话 1：只撤自身 → 403，两行都不动
    client.cookies.clear()
    client.cookies.set(_S_COOKIE, s2_token)
    s2_csrf = client.get("/api/v1/support-auth/csrf").json()["data"]["token"]
    cross = client.delete(
        f"/api/v1/support-sessions/{s1_id}", headers=_write_headers(s2_csrf)
    )
    assert cross.status_code == 403, cross.text
    assert cross.json()["error"]["code"] == "FORBIDDEN"
    assert _session_row(s1_id).status == "active"
    assert _session_row(s2_id).status == "active"

    # 会话 1 退出自身：204；会话 2 不受牵连仍可读
    client.cookies.clear()
    client.cookies.set(_S_COOKIE, s1_token)
    s1_csrf = client.get("/api/v1/support-auth/csrf").json()["data"]["token"]
    own = client.delete(
        f"/api/v1/support-sessions/{s1_id}", headers=_write_headers(s1_csrf)
    )
    assert own.status_code == 204, own.text
    assert _session_row(s1_id).status == "revoked"
    assert _session_row(s2_id).status == "active"

    # 会话 1 已撤销：再退出（视图已失效）→ 401，不改会话 2
    again = client.delete(
        f"/api/v1/support-sessions/{s1_id}", headers=_write_headers(s1_csrf)
    )
    assert again.status_code == 401, again.text
    assert _session_row(s1_id).status == "revoked"
    assert _session_row(s2_id).status == "active"

    # 服务层并发腿：路由层拦在视图失效（上方 401），CAS rowcount=0 只在并发窗口
    # 或直调时可达——行已 revoked 再撤 → 401，且绝不牵连他人会话
    with pytest.raises(ServiceError) as excinfo:
        support_sessions.revoke_support_session(
            tenant_id=tenant["id"], support_session_id=s1_id
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("AUTH_REQUIRED", 401)
    assert _session_row(s1_id).status == "revoked"
    assert _session_row(s2_id).status == "active"


# ---- 退出：CSRF+Origin 守卫（403 零写入） ----


def test_revoke_requires_csrf_and_origin(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        resource_scope=_SCOPE_JSON,
        expires_at=_now() + timedelta(hours=8),
    )
    created = _issue(client, tenant["id"], grant["id"], p_csrf)
    assert created.status_code == 201, created.text
    s_id = created.json()["data"]["support_session_id"]
    s_csrf = client.get("/api/v1/support-auth/csrf").json()["data"]["token"]
    url = f"/api/v1/support-sessions/{s_id}"

    # 缺 CSRF：403 零写入
    no_csrf = client.delete(url, headers=_ORIGIN)
    assert no_csrf.status_code == 403, no_csrf.text
    assert _session_row(s_id).status == "active"

    # Origin 不匹配：403 零写入
    bad_origin = client.delete(
        url, headers={"Origin": "http://evil.example", "X-CSRF-Token": s_csrf}
    )
    assert bad_origin.status_code == 403, bad_origin.text
    assert _session_row(s_id).status == "active"

    # 守卫补齐后正常退出（证明 403 来自守卫而非会话本身）
    ok = client.delete(url, headers=_write_headers(s_csrf))
    assert ok.status_code == 204, ok.text
    assert _session_row(s_id).status == "revoked"


# ---- M/P/S 三 Cookie audience 互斥（401）+ 垃圾 token 401 ----


def test_cookie_audience_mutual_exclusion(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_platform_membership,
    make_support_grant,
    mfa_keyring,
):
    p_csrf, p_member_id = _p_login(
        client, db_engine, make_user, make_platform_membership, mfa_keyring
    )
    tenant = make_tenant()
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=p_member_id,
        resource_scope=_SCOPE_JSON,
        expires_at=_now() + timedelta(hours=8),
    )
    created = _issue(client, tenant["id"], grant["id"], p_csrf)
    assert created.status_code == 201, created.text
    s_id = created.json()["data"]["support_session_id"]
    s_token = client.cookies.get(_S_COOKIE)
    p_token = client.cookies.get("wa_platform_session")
    assert s_token and p_token
    m_token = _m_login(client, db_engine, make_tenant, make_user)
    s_csrf = client.get("/api/v1/support-auth/csrf").json()["data"]["token"]
    assert s_csrf

    # 仅 M Cookie 打 S 端点（读与退）→ 401，S 会话不被动
    client.cookies.clear()
    client.cookies.set("wa_session", m_token)
    assert client.get("/api/v1/support-auth/csrf").status_code == 401
    m_delete = client.delete(
        f"/api/v1/support-sessions/{s_id}", headers=_write_headers(s_csrf)
    )
    assert m_delete.status_code == 401, m_delete.text
    assert _session_row(s_id).status == "active"

    # 仅 P Cookie 打 S 端点 → 401
    client.cookies.clear()
    client.cookies.set("wa_platform_session", p_token)
    assert client.get("/api/v1/support-auth/csrf").status_code == 401

    # 仅 S Cookie：S 面可用（正对照），M/P 面一律 401（不冒充、不换取）
    client.cookies.clear()
    client.cookies.set(_S_COOKIE, s_token)
    only_s = client.get("/api/v1/support-auth/csrf")
    assert only_s.status_code == 200, only_s.text
    assert client.get("/api/v1/auth/csrf").status_code == 401
    assert client.get("/api/v1/platform-auth/csrf").status_code == 401
    p_issue_denied = _issue(client, tenant["id"], grant["id"], s_csrf)
    assert p_issue_denied.status_code == 401, p_issue_denied.text
    assert _session_count(tenant["id"]) == 1  # S 换不了新会话，零新增

    # 垃圾 token：视图查不到 → 401（不泄露 token 是否存在）
    client.cookies.clear()
    client.cookies.set(_S_COOKIE, "not-a-real-support-token")
    garbage = client.get("/api/v1/support-auth/csrf")
    assert garbage.status_code == 401, garbage.text
    assert garbage.json()["error"]["code"] == "AUTH_REQUIRED"
    assert _session_row(s_id).status == "active"
