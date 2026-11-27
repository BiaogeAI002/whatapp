"""角色/权限/菜单字典与资源授权（F03 API03）：授权天花板、O9 同租户校验、If-Match CAS。

服务层直调覆盖天花板/同租户 404/IntegrityError 固定文案（str(exc) 绝不进 message——P2 教训）；
路由层覆盖 M 会话、权限门、Origin/CSRF、428/409/422 契约语义与 DTO 白名单；
restricted 会话的字典读取按 RESTRICTED_ALLOWED_PERMISSIONS 裁剪（与 /auth/me 同口径不复制）；
邀请发放侧复用同一天花板（记账 14 扩展项）；角色改权即掉线钉 F03.01 authz_version。
"""

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from totp_helpers import _totp_now

from app.modules.identity import security as sec
from app.modules.identity.services import roles as role_svc
from app.modules.identity.services.common import ServiceError

_ORIGIN = {"Origin": "http://testserver"}

_ROLE_VIEW_COLUMNS = {"id", "name", "permission_codes", "enabled", "version"}
_PERMISSION_VIEW_COLUMNS = {"code", "description"}
_MENU_VIEW_COLUMNS = {"code", "parent_code", "route_name", "permission_code", "sort"}
_GRANT_VIEW_COLUMNS = {
    "id",
    "subject_type",
    "subject_id",
    "resource_type",
    "resource_id",
    "actions",
    "expires_at",
    "version",
}


def _error(excinfo) -> ServiceError:
    err = excinfo.value
    assert isinstance(err, ServiceError)
    return err


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _write_headers(csrf: str, **extra: str) -> dict[str, str]:
    return {"Origin": "http://testserver", "X-CSRF-Token": csrf, **extra}


def _seed_member_row(
    db_engine, tenant_id: str, user_id: str, *, login_name: str, now: datetime
) -> str:
    member_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,"
                " login_name,display_name,status,authz_version)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,"
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,:display,'active',1)"
            ),
            {
                "tenant": tenant_id,
                "member": member_id,
                "user": user_id,
                "login_name": login_name,
                "display": login_name,
                "now": now,
            },
        )
    return member_id


def _seed_role(
    db_engine,
    tenant_id: str,
    *,
    name: str,
    codes: tuple[str, ...] = (),
    bind_member_id: str | None = None,
) -> str:
    """角色 + 权限码 + 可选成员绑定一次落库；permissions 字典表被逐用例清库，
    role_permissions 存码字符串不依赖字典表存在。返回 role_id。"""
    now = _now()
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:r,'-','')),:now,:now,1,:name,1)"
            ),
            {"t": tenant_id, "r": role_id, "now": now, "name": name},
        )
        if codes:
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
        if bind_member_id is not None:
            connection.execute(
                text(
                    "INSERT INTO member_roles"
                    " (tenant_id,id,created_at,updated_at,version,membership_id,role_id)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    " UNHEX(REPLACE(:m,'-','')),UNHEX(REPLACE(:r,'-','')))"
                ),
                {
                    "t": tenant_id,
                    "id": str(uuid.uuid4()),
                    "now": now,
                    "m": bind_member_id,
                    "r": role_id,
                },
            )
    return role_id


def _seed_permission_dict(db_engine, entries: list[tuple[str, str]]) -> dict[str, str]:
    """回填权限字典（G 表被逐用例清库）：按插入序错开 created_at 保证分页游标稳定。
    返回 code → 行 id。"""
    ids: dict[str, str] = {}
    base = _now()
    with db_engine.begin() as connection:
        for offset, (code, description) in enumerate(entries):
            row_id = str(uuid.uuid4())
            ids[code] = row_id
            connection.execute(
                text(
                    "INSERT INTO permissions (id, created_at, updated_at, version, code,"
                    " description) VALUES (UNHEX(REPLACE(:id,'-','')), :now, :now, 1, :code,"
                    " :description)"
                ),
                {
                    "id": row_id,
                    "now": base + timedelta(seconds=offset),
                    "code": code,
                    "description": description,
                },
            )
    return ids


def _seed_menus(
    db_engine, entries: list[tuple[str, str | None]]
) -> dict[str, str]:
    """回填菜单字典：entries = [(code, permission_code|None)]，route_name 取 code。
    按插入序错开 created_at 保证分页游标稳定。返回 code → 行 id。"""
    ids: dict[str, str] = {}
    base = _now()
    with db_engine.begin() as connection:
        for offset, (code, permission_code) in enumerate(entries):
            row_id = str(uuid.uuid4())
            ids[code] = row_id
            connection.execute(
                text(
                    "INSERT INTO menus (id, created_at, updated_at, version, code, parent_code,"
                    " route_name, permission_code, sort)"
                    " VALUES (UNHEX(REPLACE(:id,'-','')), :now, :now, 1, :code, NULL, :route,"
                    " :permission_code, :sort)"
                ),
                {
                    "id": row_id,
                    "now": base + timedelta(seconds=offset),
                    "code": code,
                    "route": f"route-{code}",
                    "permission_code": permission_code,
                    "sort": offset * 10,
                },
            )
    return ids


def _seed_operator(
    client,
    db_engine,
    make_tenant,
    make_user,
    mfa_keyring,
    *,
    login_name: str = "roleadmin",
    codes: tuple[str, ...] = ("roles.create", "roles.read"),
    tenant_status: str = "active",
):
    """租户 + active 成员 + 登录：持管理码自动配 MFA 直登（P1 管理员强制 MFA）；
    codes=() 得零权限直登成员；tenant_status=suspended 得 restricted 会话
    （权限交集被裁剪）。返回 (tenant, csrf)。"""
    needs_mfa = bool(set(codes) & sec.ADMIN_PERMISSIONS)
    tenant = make_tenant(status=tenant_status)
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
    member_id = _seed_member_row(
        db_engine, tenant["id"], user_id, login_name=login_name, now=user["created_at"]
    )
    if codes:
        _seed_role(
            db_engine,
            tenant["id"],
            name=f"role-{login_name}",
            codes=codes,
            bind_member_id=member_id,
        )
    if mfa_secret:
        challenge = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": tenant["code"],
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
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    else:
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
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    return tenant, csrf


def _login_plain(client, tenant, login_name: str) -> str:
    """无 MFA 直登并返回新会话 token（多会话切换/改权后重登用）。
    先清 cookie：客户端手工 set 的 cookie 与服务端 Set-Cookie 域属性不同，
    并存会让 httpx 抛 CookieConflict。"""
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


def _invite(
    client,
    csrf: str,
    *,
    login_name: str = "ceilguest",
    role_ids: tuple[str, ...] = (),
    idempotency_key: str = "roles-ceiling-key-001",
):
    return client.post(
        "/api/v1/members/invitations",
        json={
            "email": "ceil.guest@example.com",
            "login_name": login_name,
            "role_ids": list(role_ids),
        },
        headers={**_write_headers(csrf), "Idempotency-Key": idempotency_key},
    )


# ---- 服务层兜底：与预检无关的 IntegrityError 同样只回固定文案 ----


def test_integrity_fallback_generic_keeps_fixed_message():
    # 任何底层约束失败都不把 str(exc)（含 INSERT 参数）拼进 message——P2 泄漏教训
    err = role_svc._conflict_from_integrity(
        IntegrityError("INSERT INTO roles ...", {}, Exception("boom-secret-values"))
    )
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "角色数据冲突，请刷新后重试"
    assert "boom" not in err.message and "IntegrityError" not in err.message


# ---- 授权天花板（纯函数）：requested - actor 非空即 403 并列出越权码 ----


def test_assert_grantable_lists_overflow_codes():
    with pytest.raises(ServiceError) as excinfo:
        role_svc.assert_grantable({"a.b", "c.d"}, {"a.b", "a.e", "z.f"})
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("FORBIDDEN", 403)
    assert err.message == "不能授予自己没有的权限"
    assert err.details == [
        {"field": "permission_codes", "reason": "a.e"},
        {"field": "permission_codes", "reason": "z.f"},
    ]
    # 子集与空集不触发天花板（空角色/原样保存是合法操作）
    role_svc.assert_grantable({"a.b"}, {"a.b"})
    role_svc.assert_grantable({"a.b"}, set())


# ---- 角色创建：DTO 白名单、同名 409 预检 + IntegrityError 兜底、空名/超宽拒绝 ----


def test_create_role_returns_dto_and_lists_tenant_scoped(make_tenant):
    tenant = make_tenant()
    other = make_tenant()
    created = role_svc.create_role(
        tenant["id"],
        name="运营",
        permission_codes=["members.invite", "members.invite"],
        enabled=True,
        actor_permissions={"members.invite", "roles.create"},
    )
    assert set(created) == _ROLE_VIEW_COLUMNS
    assert created["permission_codes"] == ["members.invite"]  # 重复码去重后落库
    assert created["enabled"] is True and created["version"] == 1

    foreign = role_svc.create_role(
        other["id"],
        name="别家角色",
        permission_codes=[],
        enabled=True,
        actor_permissions=set(),
    )
    rows, _ = role_svc.list_roles(tenant["id"], limit=20, cursor=None)
    assert [row["name"] for row in rows] == ["运营"]
    assert foreign["id"] not in {row["id"] for row in rows}


def test_create_role_duplicate_name_is_fixed_409(make_tenant):
    tenant = make_tenant()
    role_svc.create_role(
        tenant["id"], name="重名", permission_codes=[], enabled=True, actor_permissions=set()
    )
    with pytest.raises(ServiceError) as excinfo:
        role_svc.create_role(
            tenant["id"],
            name="重名",
            permission_codes=[],
            enabled=True,
            actor_permissions=set(),
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "角色名已被占用"


def test_create_role_integrity_fallback_keeps_fixed_message(make_tenant, monkeypatch):
    tenant = make_tenant()
    role_svc.create_role(
        tenant["id"], name="抢先", permission_codes=[], enabled=True, actor_permissions=set()
    )
    # 预检到插入之间他者抢先占位：唯一键兜底回固定 409 文案，绝不携带 str(exc)
    monkeypatch.setattr(role_svc, "_name_taken", lambda *_args, **_kwargs: False)
    with pytest.raises(ServiceError) as excinfo:
        role_svc.create_role(
            tenant["id"], name="抢先", permission_codes=[], enabled=True, actor_permissions=set()
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "角色名已被占用"
    assert "IntegrityError" not in err.message


def test_create_role_rejects_blank_and_oversized_name(make_tenant):
    tenant = make_tenant()
    with pytest.raises(ServiceError) as blank:
        role_svc.create_role(
            tenant["id"], name="   ", permission_codes=[], enabled=True, actor_permissions=set()
        )
    assert (_error(blank).code, _error(blank).status_code) == ("INVALID_REQUEST", 400)
    with pytest.raises(ServiceError) as oversized:
        role_svc.create_role(
            tenant["id"],
            name="名" * 81,
            permission_codes=[],
            enabled=True,
            actor_permissions=set(),
        )
    assert (_error(oversized).code, _error(oversized).status_code) == ("INVALID_REQUEST", 400)


def test_create_role_ceiling_rejects_unheld_codes(make_tenant):
    tenant = make_tenant()
    with pytest.raises(ServiceError) as excinfo:
        role_svc.create_role(
            tenant["id"],
            name="越权",
            permission_codes=["members.invite", "support.approve"],
            enabled=True,
            actor_permissions={"members.invite", "roles.create"},
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("FORBIDDEN", 403)
    assert err.message == "不能授予自己没有的权限"
    assert err.details == [{"field": "permission_codes", "reason": "support.approve"}]
    # 天花板拒绝后不落任何行
    rows, _ = role_svc.list_roles(tenant["id"], limit=20, cursor=None)
    assert rows == []


# ---- 角色读取与分页、If-Match CAS、改权即掉线（F03.01） ----


def test_list_roles_paginates_with_cursor(make_tenant):
    tenant = make_tenant()
    for name in ("一", "二", "三"):
        role_svc.create_role(
            tenant["id"], name=name, permission_codes=[], enabled=True, actor_permissions=set()
        )
    page1, cursor1 = role_svc.list_roles(tenant["id"], limit=2, cursor=None)
    assert len(page1) == 2
    assert cursor1 == page1[-1]["id"]
    page2, cursor2 = role_svc.list_roles(tenant["id"], limit=2, cursor=cursor1)
    assert len(page2) == 1 and cursor2 is None
    seen = {row["id"] for row in page1} | {row["id"] for row in page2}
    assert len(seen) == 3


def test_get_role_scoped_and_stale_version_conflict(make_tenant):
    tenant = make_tenant()
    other = make_tenant()
    created = role_svc.create_role(
        tenant["id"], name="详情", permission_codes=[], enabled=True, actor_permissions=set()
    )
    fetched = role_svc.get_role(tenant["id"], created["id"])
    assert fetched == created

    with pytest.raises(ServiceError) as missing:
        role_svc.get_role(tenant["id"], str(uuid.uuid4()))
    assert (_error(missing).code, _error(missing).status_code) == ("RESOURCE_NOT_FOUND", 404)
    with pytest.raises(ServiceError) as foreign:
        role_svc.get_role(other["id"], created["id"])
    assert (_error(foreign).code, _error(foreign).status_code) == ("RESOURCE_NOT_FOUND", 404)

    with pytest.raises(ServiceError) as stale:
        role_svc.update_role(
            tenant["id"],
            created["id"],
            expected_version=99,
            changes={"name": "改名"},
            actor_permissions=set(),
        )
    err = _error(stale)
    assert (err.code, err.status_code) == ("VERSION_CONFLICT", 409)
    assert err.details == [{"field": "version", "reason": "stale"}]


def test_update_role_rename_bumps_version_and_replaces_codes(make_tenant):
    tenant = make_tenant()
    created = role_svc.create_role(
        tenant["id"],
        name="改前",
        permission_codes=["members.read"],
        enabled=True,
        actor_permissions={"members.read", "roles.update"},
    )
    updated = role_svc.update_role(
        tenant["id"],
        created["id"],
        expected_version=1,
        changes={"name": "改后", "permission_codes": ["members.read", "tenant.read"]},
        actor_permissions={"members.read", "tenant.read", "roles.update"},
    )
    assert updated["name"] == "改后"
    assert updated["permission_codes"] == ["members.read", "tenant.read"]
    assert updated["version"] == 2
    # role_permissions 整表替换后按角色回读一致
    fetched = role_svc.get_role(tenant["id"], created["id"])
    assert fetched["permission_codes"] == ["members.read", "tenant.read"]


def test_update_role_ceiling_and_empty_changes(make_tenant):
    tenant = make_tenant()
    created = role_svc.create_role(
        tenant["id"],
        name="天花板",
        permission_codes=["members.read"],
        enabled=True,
        actor_permissions={"members.read", "roles.update"},
    )
    with pytest.raises(ServiceError) as excinfo:
        role_svc.update_role(
            tenant["id"],
            created["id"],
            expected_version=1,
            changes={"permission_codes": ["members.read", "support.approve"]},
            actor_permissions={"members.read", "roles.update"},
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("FORBIDDEN", 403)
    assert err.message == "不能授予自己没有的权限"
    assert err.details == [{"field": "permission_codes", "reason": "support.approve"}]

    # 空 changes 只读回当前版本，不落版本
    unchanged = role_svc.update_role(
        tenant["id"], created["id"], expected_version=1, changes={}, actor_permissions=set()
    )
    assert unchanged["version"] == 1
    with pytest.raises(ServiceError) as unknown:
        role_svc.update_role(
            tenant["id"],
            created["id"],
            expected_version=1,
            changes={"bogus": 1},
            actor_permissions=set(),
        )
    err = _error(unknown)
    assert (err.code, err.status_code) == ("INVALID_REQUEST", 400)
    assert "bogus" in err.message


def test_update_role_scoped_404_and_name_conflict(make_tenant):
    tenant = make_tenant()
    other = make_tenant()
    first = role_svc.create_role(
        tenant["id"], name="甲", permission_codes=[], enabled=True, actor_permissions=set()
    )
    role_svc.create_role(
        tenant["id"], name="乙", permission_codes=[], enabled=True, actor_permissions=set()
    )
    with pytest.raises(ServiceError) as conflict:
        role_svc.update_role(
            tenant["id"],
            first["id"],
            expected_version=1,
            changes={"name": "乙"},
            actor_permissions=set(),
        )
    err = _error(conflict)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "角色名已被占用"

    with pytest.raises(ServiceError) as missing:
        role_svc.update_role(
            tenant["id"],
            str(uuid.uuid4()),
            expected_version=1,
            changes={"name": "无"},
            actor_permissions=set(),
        )
    assert (_error(missing).code, _error(missing).status_code) == ("RESOURCE_NOT_FOUND", 404)
    with pytest.raises(ServiceError) as foreign:
        role_svc.update_role(
            other["id"],
            first["id"],
            expected_version=1,
            changes={"name": "越界"},
            actor_permissions=set(),
        )
    assert (_error(foreign).code, _error(foreign).status_code) == ("RESOURCE_NOT_FOUND", 404)


def test_update_role_integrity_fallback_keeps_fixed_message(make_tenant, monkeypatch):
    tenant = make_tenant()
    first = role_svc.create_role(
        tenant["id"], name="占位一", permission_codes=[], enabled=True, actor_permissions=set()
    )
    role_svc.create_role(
        tenant["id"], name="占位二", permission_codes=[], enabled=True, actor_permissions=set()
    )
    monkeypatch.setattr(role_svc, "_name_taken", lambda *_args, **_kwargs: False)
    with pytest.raises(ServiceError) as excinfo:
        role_svc.update_role(
            tenant["id"],
            first["id"],
            expected_version=1,
            changes={"name": "占位二"},
            actor_permissions=set(),
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "角色名已被占用"
    assert "IntegrityError" not in err.message


def test_permission_change_bumps_member_authz_name_change_does_not(make_tenant, db_engine):
    """F03.01：改权限集/启停即绑定成员 authz_version+1（旧会话失效）；
    仅改名不动授权维度，旧会话继续可用。"""
    tenant = make_tenant()
    viewer_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (id,created_at,updated_at,version,email_normalized,"
                " password_hash, mfa_secret_ref, disabled)"
                " VALUES (UNHEX(REPLACE(:id,'-','')),:now,:now,1,:email,'seed-hash',NULL,0)"
            ),
            {"id": viewer_id, "now": _now(), "email": f"v{uuid.uuid4().hex[:8]}@synth.cn"},
        )
    member_id = _seed_member_row(
        db_engine,
        tenant["id"],
        viewer_id,
        login_name="viewer",
        now=_now(),
    )
    role_id = _seed_role(
        db_engine, tenant["id"], name="查看角色", codes=("members.read",),
        bind_member_id=member_id,
    )
    role_svc.create_role(
        tenant["id"], name="管理", permission_codes=[], enabled=True, actor_permissions=set()
    )

    def _authz_version() -> int:
        with db_engine.connect() as connection:
            return connection.execute(
                text(
                    "SELECT authz_version FROM memberships"
                    " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:m,'-',''))"
                ),
                {"t": tenant["id"], "m": member_id},
            ).scalar_one()

    assert _authz_version() == 1
    # 仅改名：授权维度不变，不递增 authz_version
    role_svc.update_role(
        tenant["id"], role_id, expected_version=1, changes={"name": "查看角色v2"},
        actor_permissions=set(),
    )
    assert _authz_version() == 1
    # 清空权限集：授权维度变化 → 绑定成员 authz_version+1
    role_svc.update_role(
        tenant["id"], role_id, expected_version=2, changes={"permission_codes": []},
        actor_permissions=set(),
    )
    assert _authz_version() == 2
    # 停用角色同样收回有效授权 → 再 +1
    updated = role_svc.update_role(
        tenant["id"], role_id, expected_version=3, changes={"enabled": False},
        actor_permissions=set(),
    )
    assert updated["enabled"] is False and updated["version"] == 4
    assert _authz_version() == 3


def test_update_role_cas_rowcount_race_is_version_conflict(make_tenant, db_engine, monkeypatch):
    tenant = make_tenant()
    created = role_svc.create_role(
        tenant["id"], name="竞态", permission_codes=[], enabled=True, actor_permissions=set()
    )
    # 版本预检通过后、落库前被并发改写：单条 UPDATE 的版本谓词 rowcount=0 → 409
    original = role_svc._clean_name

    def _race_then_clean(name: str) -> str:
        cleaned = original(name)
        # 独立连接模拟并发改写：外层事务的版本谓词 UPDATE 将 rowcount=0
        with db_engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE roles SET version=99"
                    " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:r,'-',''))"
                ),
                {"t": tenant["id"], "r": created["id"]},
            )
        return cleaned

    monkeypatch.setattr(role_svc, "_clean_name", _race_then_clean)
    with pytest.raises(ServiceError) as excinfo:
        role_svc.update_role(
            tenant["id"],
            created["id"],
            expected_version=1,
            changes={"name": "竞态改名"},
            actor_permissions=set(),
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("VERSION_CONFLICT", 409)


# ---- 权限/菜单字典：有效权限集过滤、restricted 裁剪、游标分页 ----


def test_permission_dictionary_filters_by_effective_set_and_paginates(clean_tables, db_engine):
    _seed_permission_dict(
        db_engine,
        [
            ("members.read", "M 读成员"),
            ("roles.read", "M 读角色"),
            ("support.approve", "M 批准支持申请"),
        ],
    )
    page1, cursor1 = role_svc.list_permission_dictionary(
        effective_permissions={"members.read", "roles.read"}, limit=1, cursor=None
    )
    assert [row["code"] for row in page1] == ["members.read"]
    assert set(page1[0]) == _PERMISSION_VIEW_COLUMNS
    assert page1[0]["description"] == "M 读成员"
    assert cursor1 is not None
    page2, cursor2 = role_svc.list_permission_dictionary(
        effective_permissions={"members.read", "roles.read"}, limit=5, cursor=cursor1
    )
    assert [row["code"] for row in page2] == ["roles.read"]
    assert cursor2 is None
    # 未持有码绝不外泄
    assert all(row["code"] != "support.approve" for row in page1 + page2)


def test_permission_dictionary_cursor_paths(clean_tables, db_engine):
    ids = _seed_permission_dict(
        db_engine,
        [("members.read", "M 读成员"), ("roles.read", "M 读角色"), ("menus.read", "M 读菜单")],
    )
    with pytest.raises(ServiceError) as malformed:
        role_svc.list_permission_dictionary(
            effective_permissions={"members.read"}, limit=10, cursor="not-a-uuid"
        )
    assert (_error(malformed).code, _error(malformed).status_code) == ("INVALID_REQUEST", 400)
    # 筛选集外的锚点行（码已被裁掉）按 §1"变更筛选后旧 cursor 拒绝"回 400
    with pytest.raises(ServiceError) as filtered:
        role_svc.list_permission_dictionary(
            effective_permissions={"members.read"}, limit=10, cursor=ids["roles.read"]
        )
    err = _error(filtered)
    assert (err.code, err.status_code) == ("INVALID_REQUEST", 400)
    assert err.message == "cursor 无效或已失效"


def test_menu_dictionary_filters_null_and_held_codes(clean_tables, db_engine):
    _seed_menus(
        db_engine,
        [("menu.root", None), ("menu.roles", "roles.read"), ("menu.members", "members.read")],
    )
    rows, cursor = role_svc.list_menu_dictionary(
        effective_permissions={"roles.read"}, limit=10, cursor=None
    )
    assert [row["code"] for row in rows] == ["menu.root", "menu.roles"]
    assert set(rows[0]) == _MENU_VIEW_COLUMNS
    assert cursor is None
    # 空权限集只回无权限要求的菜单（菜单不替代授权）
    rows, _ = role_svc.list_menu_dictionary(effective_permissions=set(), limit=10, cursor=None)
    assert [row["code"] for row in rows] == ["menu.root"]


def test_menu_dictionary_paginates_with_cursor(clean_tables, db_engine):
    _seed_menus(
        db_engine,
        [("m.a", "x.read"), ("m.b", "x.read"), ("m.c", None)],
    )
    page1, cursor1 = role_svc.list_menu_dictionary(
        effective_permissions={"x.read"}, limit=2, cursor=None
    )
    assert len(page1) == 2 and cursor1 is not None
    page2, cursor2 = role_svc.list_menu_dictionary(
        effective_permissions={"x.read"}, limit=2, cursor=cursor1
    )
    assert len(page2) == 1 and cursor2 is None
    codes = {row["code"] for row in page1 + page2}
    assert codes == {"m.a", "m.b", "m.c"}
    with pytest.raises(ServiceError) as malformed:
        role_svc.list_menu_dictionary(
            effective_permissions={"x.read"}, limit=2, cursor="not-a-uuid"
        )
    assert (_error(malformed).code, _error(malformed).status_code) == ("INVALID_REQUEST", 400)


# ---- 资源授权：O9 同租户补偿校验（越租户/不存在统一 404） ----


def test_create_resource_grant_returns_masked_dto(make_tenant, make_membership, make_organization):
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"])
    org = make_organization(tenant_id=tenant["id"], name="被授权组织", parent_id=None)
    expires = (datetime.now(UTC) + timedelta(days=1)).replace(microsecond=0)
    grant = role_svc.create_resource_grant(
        tenant["id"],
        subject_type="member",
        subject_id=member["id"],
        resource_type="organization",
        resource_id=org["id"],
        actions=["read", "export"],
        expires_at=expires,
    )
    assert set(grant) == _GRANT_VIEW_COLUMNS
    assert grant["subject_type"] == "member" and grant["subject_id"] == member["id"]
    assert grant["resource_type"] == "organization" and grant["resource_id"] == org["id"]
    assert grant["actions"] == ["read", "export"]
    assert grant["expires_at"] == expires.strftime("%Y-%m-%dT%H:%M:%S.000000Z")
    assert grant["version"] == 1
    # 不序列化 tenant_id（DTO 白名单）
    assert "tenant_id" not in grant

    no_expiry = role_svc.create_resource_grant(
        tenant["id"],
        subject_type="organization",
        subject_id=org["id"],
        resource_type="member",
        resource_id=member["id"],
        actions=["read"],
        expires_at=None,
    )
    assert no_expiry["expires_at"] is None
    # naive UTC 入参原样落库（不重复折算），带 tz 入参在上例已验折算
    naive_expiry = (expires + timedelta(days=1)).replace(tzinfo=None)
    naive = role_svc.create_resource_grant(
        tenant["id"],
        subject_type="member",
        subject_id=member["id"],
        resource_type="organization",
        resource_id=org["id"],
        actions=["read"],
        expires_at=naive_expiry,
    )
    assert naive["expires_at"] == naive_expiry.strftime("%Y-%m-%dT%H:%M:%S.000000Z")


def test_create_resource_grant_subject_must_exist_in_tenant(
    make_tenant, make_membership, make_organization
):
    tenant = make_tenant()
    other = make_tenant()
    foreign_member = make_membership(tenant_id=other["id"])
    org = make_organization(tenant_id=tenant["id"], name="本租户组织", parent_id=None)
    with pytest.raises(ServiceError) as foreign:
        role_svc.create_resource_grant(
            tenant["id"],
            subject_type="member",
            subject_id=foreign_member["id"],
            resource_type="organization",
            resource_id=org["id"],
            actions=["read"],
            expires_at=None,
        )
    err = _error(foreign)
    assert (err.code, err.status_code) == ("RESOURCE_NOT_FOUND", 404)
    assert err.message == "授权主体不存在"

    with pytest.raises(ServiceError) as missing:
        role_svc.create_resource_grant(
            tenant["id"],
            subject_type="member",
            subject_id=str(uuid.uuid4()),
            resource_type="organization",
            resource_id=org["id"],
            actions=["read"],
            expires_at=None,
        )
    assert (_error(missing).code, _error(missing).status_code) == ("RESOURCE_NOT_FOUND", 404)
    # 未登记的主体类型同样 404（路由 schema 另以 Literal 422 兜底）
    with pytest.raises(ServiceError) as unsupported:
        role_svc.create_resource_grant(
            tenant["id"],
            subject_type="group",
            subject_id=str(uuid.uuid4()),
            resource_type="organization",
            resource_id=org["id"],
            actions=["read"],
            expires_at=None,
        )
    assert (_error(unsupported).code, _error(unsupported).status_code) == (
        "RESOURCE_NOT_FOUND",
        404,
    )


def test_create_resource_grant_resource_must_exist_in_tenant(
    make_tenant, make_membership, make_organization
):
    tenant = make_tenant()
    other = make_tenant()
    member = make_membership(tenant_id=tenant["id"])
    foreign_org = make_organization(tenant_id=other["id"], name="别家组织", parent_id=None)
    with pytest.raises(ServiceError) as cross:
        role_svc.create_resource_grant(
            tenant["id"],
            subject_type="member",
            subject_id=member["id"],
            resource_type="organization",
            resource_id=foreign_org["id"],
            actions=["read"],
            expires_at=None,
        )
    err = _error(cross)
    assert (err.code, err.status_code) == ("RESOURCE_NOT_FOUND", 404)
    assert err.message == "资源不存在"

    with pytest.raises(ServiceError) as unknown_type:
        role_svc.create_resource_grant(
            tenant["id"],
            subject_type="member",
            subject_id=member["id"],
            resource_type="connection",
            resource_id=str(uuid.uuid4()),
            actions=["read"],
            expires_at=None,
        )
    err = _error(unknown_type)
    assert (err.code, err.status_code) == ("RESOURCE_NOT_FOUND", 404)
    assert err.message == "资源不存在"  # 未登记类型与不存在同文案，不泄露部署能力面

    with pytest.raises(ServiceError) as missing:
        role_svc.create_resource_grant(
            tenant["id"],
            subject_type="member",
            subject_id=member["id"],
            resource_type="organization",
            resource_id=str(uuid.uuid4()),
            actions=["read"],
            expires_at=None,
        )
    assert (_error(missing).code, _error(missing).status_code) == ("RESOURCE_NOT_FOUND", 404)


def test_delete_resource_grant_scoped(make_tenant, make_membership, make_organization):
    tenant = make_tenant()
    other = make_tenant()
    member = make_membership(tenant_id=tenant["id"])
    org = make_organization(tenant_id=tenant["id"], name="组织", parent_id=None)
    grant = role_svc.create_resource_grant(
        tenant["id"],
        subject_type="member",
        subject_id=member["id"],
        resource_type="organization",
        resource_id=org["id"],
        actions=["read"],
        expires_at=None,
    )
    assert role_svc.delete_resource_grant(tenant["id"], grant["id"]) is None
    with pytest.raises(ServiceError) as again:
        role_svc.delete_resource_grant(tenant["id"], grant["id"])
    err = _error(again)
    assert (err.code, err.status_code) == ("RESOURCE_NOT_FOUND", 404)
    assert err.message == "授权不存在"
    with pytest.raises(ServiceError) as foreign:
        role_svc.delete_resource_grant(other["id"], str(uuid.uuid4()))
    assert (_error(foreign).code, _error(foreign).status_code) == ("RESOURCE_NOT_FOUND", 404)


# ---- 路由：M 会话（8 条路径一律 401 起步） ----


def test_routes_require_m_session(client):
    """一个 op 一行**字面 URL** 调用。

    扫描器只按「同一函数内字面 URL + 响应变量上的 status_code 断言」绑定数据流；
    写成 `client.request(method, path)` 循环时用例照样全绿，但 covered 不会涨
    （v6 实测：本函数 8 条路径全被算作缺口）。断言内容与原来逐字相同，没有放宽。
    """
    role_id = str(uuid.uuid4())

    listed = client.get("/api/v1/roles")
    assert listed.status_code == 401, listed.text
    assert listed.json()["error"]["code"] == "AUTH_REQUIRED"

    created = client.post("/api/v1/roles", json={"name": "x", "permission_codes": []})
    assert created.status_code == 401, created.text
    assert created.json()["error"]["code"] == "AUTH_REQUIRED"

    detail = client.get(f"/api/v1/roles/{role_id}")
    assert detail.status_code == 401, detail.text
    assert detail.json()["error"]["code"] == "AUTH_REQUIRED"

    patched = client.patch(f"/api/v1/roles/{role_id}", json={"name": "y"})
    assert patched.status_code == 401, patched.text
    assert patched.json()["error"]["code"] == "AUTH_REQUIRED"

    permissions = client.get("/api/v1/permissions")
    assert permissions.status_code == 401, permissions.text
    assert permissions.json()["error"]["code"] == "AUTH_REQUIRED"

    menus = client.get("/api/v1/menus")
    assert menus.status_code == 401, menus.text
    assert menus.json()["error"]["code"] == "AUTH_REQUIRED"

    granted = client.post(
        "/api/v1/resource-grants",
        json={
            "subject_type": "member",
            "subject_id": str(uuid.uuid4()),
            "resource_type": "organization",
            "resource_id": str(uuid.uuid4()),
            "actions": ["read"],
        },
    )
    assert granted.status_code == 401, granted.text
    assert granted.json()["error"]["code"] == "AUTH_REQUIRED"

    revoked = client.delete(f"/api/v1/resource-grants/{role_id}")
    assert revoked.status_code == 401, revoked.text
    assert revoked.json()["error"]["code"] == "AUTH_REQUIRED"


def test_write_routes_require_origin_and_csrf(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_membership, make_organization
):
    tenant, csrf = _seed_operator(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="writer",
        codes=(
            "roles.create",
            "roles.update",
            "roles.read",
            "resource_grants.create",
            "resource_grants.delete",
        ),
    )
    member = make_membership(tenant_id=tenant["id"])
    org = make_organization(tenant_id=tenant["id"], name="资源组织", parent_id=None)
    grant = role_svc.create_resource_grant(
        tenant["id"],
        subject_type="member",
        subject_id=member["id"],
        resource_type="organization",
        resource_id=org["id"],
        actions=["read"],
        expires_at=None,
    )
    created = role_svc.create_role(
        tenant["id"], name="写门角色", permission_codes=[], enabled=True, actor_permissions=set()
    )
    writes = [
        ("POST", "/api/v1/roles", {"name": "新建", "permission_codes": []}),
        ("PATCH", f"/api/v1/roles/{created['id']}", {"name": "改名"}),
        (
            "POST",
            "/api/v1/resource-grants",
            {
                "subject_type": "member",
                "subject_id": member["id"],
                "resource_type": "organization",
                "resource_id": org["id"],
                "actions": ["read"],
            },
        ),
        ("DELETE", f"/api/v1/resource-grants/{grant['id']}", None),
    ]
    for method, path, body in writes:
        # 缺 Origin：与 /auth 写端点同源拒绝
        no_origin = client.request(
            method, path, json=body, headers={"X-CSRF-Token": csrf}
        )
        assert no_origin.status_code == 403, f"{method} {path}: {no_origin.text}"
        assert no_origin.json()["error"]["message"] == "Origin 校验失败"
        # Origin 对但缺 CSRF 头
        no_csrf = client.request(method, path, json=body, headers=_ORIGIN)
        assert no_csrf.status_code == 403, f"{method} {path}: {no_csrf.text}"
        assert no_csrf.json()["error"]["message"] == "CSRF 校验失败"
    # CSRF 齐但 PATCH 缺 If-Match → 428（写门顺序：会话→权限门→CSRF→If-Match）
    missing_if_match = client.patch(
        f"/api/v1/roles/{created['id']}", json={"name": "仍改"}, headers=_write_headers(csrf)
    )
    assert missing_if_match.status_code == 428, missing_if_match.text
    assert missing_if_match.json()["error"]["code"] == "PRECONDITION_REQUIRED"


# ---- 路由：权限门（roles.* / resource_grants.*） ----


def test_roles_endpoints_gated_by_permission_codes(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    # 零权限成员（直登）：读角色列表与详情都在权限门前 403，拿不到门后任何语义
    _, plain_csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        login_name="bystander", codes=(),
    )
    listed = client.get("/api/v1/roles")
    assert listed.status_code == 403, listed.text
    assert listed.json()["error"] == {
        "code": "FORBIDDEN",
        "message": "权限不足",
        "details": None,
    }
    detail = client.get(f"/api/v1/roles/{uuid.uuid4()}")
    assert detail.status_code == 403, detail.text

    # 持 roles.read 但无 roles.create：可读列表，创建 403（只改菜单不等于赋予 API 权限）
    reader_tenant, reader_csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        login_name="rolereader", codes=("roles.read",),
    )
    allowed_read = client.get("/api/v1/roles")
    assert allowed_read.status_code == 200, allowed_read.text
    denied_create = client.post(
        "/api/v1/roles",
        json={"name": "偷建", "permission_codes": []},
        headers=_write_headers(reader_csrf),
    )
    assert denied_create.status_code == 403, denied_create.text
    assert denied_create.json()["error"]["message"] == "权限不足"
    # 读门通过：只见本租户的行（操作者种子角色），DTO 白名单成立
    assert [row["name"] for row in allowed_read.json()["data"]] == ["role-rolereader"]
    assert all(set(row) == _ROLE_VIEW_COLUMNS for row in allowed_read.json()["data"])


def test_create_role_route_201_with_location_etag_and_ceiling(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        login_name="rolecreator", codes=("roles.create", "roles.read", "members.invite"),
    )
    created = client.post(
        "/api/v1/roles",
        json={"name": "发起者", "permission_codes": ["members.invite", "roles.create"]},
        headers=_write_headers(csrf),
    )
    assert created.status_code == 201, created.text
    body = created.json()["data"]
    assert set(body) == _ROLE_VIEW_COLUMNS
    assert body["permission_codes"] == ["members.invite", "roles.create"]
    assert created.headers["location"] == f"/api/v1/roles/{body['id']}"
    assert created.headers["etag"] == '"1"'

    listed = client.get("/api/v1/roles")
    assert listed.status_code == 200
    listed_ids = {row["id"] for row in listed.json()["data"]}
    # 列表含操作者种子角色与新建角色（本租户范围），DTO 白名单逐行成立
    assert body["id"] in listed_ids and len(listed_ids) == 2
    assert all(set(row) == _ROLE_VIEW_COLUMNS for row in listed.json()["data"])
    assert listed.json()["page"]["limit"] == 20

    # 天花板：把调用者没有的码塞进角色 → 403 并在 details 列出越权码
    overflow = client.post(
        "/api/v1/roles",
        json={"name": "越权", "permission_codes": ["roles.create", "support.approve"]},
        headers=_write_headers(csrf),
    )
    assert overflow.status_code == 403, overflow.text
    err = overflow.json()["error"]
    assert err["code"] == "FORBIDDEN"
    assert err["message"] == "不能授予自己没有的权限"
    assert err["details"] == [
        {"field": "permission_codes", "reason": "support.approve"},
    ]
    # 未定义字段按契约拒绝
    extra = client.post(
        "/api/v1/roles",
        json={"name": "多余", "permission_codes": [], "bogus": 1},
        headers=_write_headers(csrf),
    )
    assert extra.status_code == 422, extra.text
    assert extra.json()["error"]["code"] == "VALIDATION_FAILED"


def test_patch_role_route_cas_and_authz_invalidation(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    """F03.01 路由闭环：改名旧会话仍活；清权限/停用后旧会话 /auth/me 401。"""
    tenant, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        login_name="roleeditor",
        codes=("roles.read", "roles.create", "roles.update", "members.read"),
    )
    viewer_user = make_user(password_hash=sec.hash_password("correct-password-123"))
    viewer_id = _seed_member_row(
        db_engine, tenant["id"], viewer_user["id"], login_name="viewer", now=_now()
    )
    role_id = _seed_role(
        db_engine, tenant["id"], name="查看角色", codes=("members.read",),
        bind_member_id=viewer_id,
    )
    admin_token = client.cookies.get("wa_session")
    viewer_token = _login_plain(client, tenant, "viewer")

    def _viewer_me(expected: int) -> dict | None:
        _switch_token(client, viewer_token)
        me = client.get("/api/v1/auth/me")
        assert me.status_code == expected, me.text
        return me.json()["data"] if expected == 200 else None

    alive = _viewer_me(200)
    assert alive is not None
    assert "members.read" in alive["permissions"]

    _switch_token(client, admin_token)
    detail = client.get(f"/api/v1/roles/{role_id}")
    assert detail.status_code == 200, detail.text
    assert detail.headers["etag"] == '"1"'
    stale = client.patch(
        f"/api/v1/roles/{role_id}",
        json={"name": "查"},
        headers=_write_headers(csrf, **{"If-Match": '"9"'}),
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
    # 显式 null 不接受（清空权限用空数组）：请求参数 422
    null_name = client.patch(
        f"/api/v1/roles/{role_id}",
        json={"name": None},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert null_name.status_code == 422, null_name.text
    assert null_name.json()["error"]["code"] == "VALIDATION_FAILED"

    renamed = client.patch(
        f"/api/v1/roles/{role_id}",
        json={"name": "查看角色v2"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["data"]["version"] == 2
    assert renamed.headers["etag"] == '"2"'
    # 仅改名不动授权维度：旧会话继续可用
    assert _viewer_me(200) is not None

    _switch_token(client, admin_token)
    # 天花板在 PATCH 侧同口径：塞进调用者没有的码 → 403（不落库、版本不动）
    overflow = client.patch(
        f"/api/v1/roles/{role_id}",
        json={"permission_codes": ["members.read", "support.approve"]},
        headers=_write_headers(csrf, **{"If-Match": '"2"'}),
    )
    assert overflow.status_code == 403, overflow.text
    assert overflow.json()["error"]["details"] == [
        {"field": "permission_codes", "reason": "support.approve"},
    ]
    cleared = client.patch(
        f"/api/v1/roles/{role_id}",
        json={"permission_codes": []},
        headers=_write_headers(csrf, **{"If-Match": '"2"'}),
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["data"]["permission_codes"] == []
    # 改权即掉线：绑定成员旧会话下一次 /auth/me 401
    assert _viewer_me(401) is None

    viewer_token = _login_plain(client, tenant, "viewer")
    assert _viewer_me(200) is not None
    _switch_token(client, admin_token)
    disabled = client.patch(
        f"/api/v1/roles/{role_id}",
        json={"enabled": False},
        headers=_write_headers(csrf, **{"If-Match": '"3"'}),
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["data"]["enabled"] is False
    # 停用角色同样收回有效授权 → 旧会话再 401
    assert _viewer_me(401) is None


def test_role_changes_write_safe_tenant_audit(
    client,
    db_engine,
    make_tenant,
    make_user,
    mfa_keyring,
):
    _, csrf = _seed_operator(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="roleauditor",
        codes=(
            "roles.create",
            "roles.update",
            "roles.read",
            "members.read",
            "audit.read",
        ),
    )
    actor_id = client.get("/api/v1/auth/me").json()["data"]["member"]["id"]
    created = client.post(
        "/api/v1/roles",
        json={
            "name": "审计角色",
            "permission_codes": ["members.read"],
            "enabled": True,
        },
        headers=_write_headers(csrf),
    )
    assert created.status_code == 201, created.text
    role = created.json()["data"]

    updated = client.patch(
        f"/api/v1/roles/{role['id']}",
        json={"permission_codes": [], "enabled": False},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert updated.status_code == 200, updated.text

    create_rows = client.get(
        "/api/v1/audit-logs",
        params={"action": "role.create"},
    ).json()["data"]
    update_rows = client.get(
        "/api/v1/audit-logs",
        params={"action": "role.update"},
    ).json()["data"]
    assert len(create_rows) == 1
    assert len(update_rows) == 1
    assert create_rows[0]["actor_id"] == actor_id
    assert create_rows[0]["resource_id"] == role["id"]
    assert create_rows[0]["redacted_diff"] == {
        "name": "审计角色",
        "permission_codes": ["members.read"],
        "enabled": True,
    }
    assert update_rows[0]["resource_id"] == role["id"]
    assert update_rows[0]["redacted_diff"] == {
        "changed_fields": ["permission_codes", "enabled"],
        "before": {
            "name": "审计角色",
            "permission_codes": ["members.read"],
            "enabled": True,
        },
        "after": {
            "name": "审计角色",
            "permission_codes": [],
            "enabled": False,
        },
    }

    empty = client.patch(
        f"/api/v1/roles/{role['id']}",
        json={},
        headers=_write_headers(csrf, **{"If-Match": '"2"'}),
    )
    assert empty.status_code == 200, empty.text
    assert len(
        client.get(
            "/api/v1/audit-logs",
            params={"action": "role.update"},
        ).json()["data"]
    ) == 1


def test_role_audit_failure_rolls_back_role(
    client,
    db_engine,
    make_tenant,
    make_user,
    mfa_keyring,
    monkeypatch,
):
    from app.modules.identity import audit

    _, csrf = _seed_operator(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="roleauditfail",
        codes=("roles.create", "roles.read"),
    )

    def fail(*args, **kwargs):
        del args, kwargs
        raise ServiceError("INTERNAL", "audit failed", status_code=500)

    monkeypatch.setattr(audit, "record_tenant_audit", fail)
    response = client.post(
        "/api/v1/roles",
        json={"name": "不能落库", "permission_codes": []},
        headers=_write_headers(csrf),
    )
    assert response.status_code == 500
    with db_engine.connect() as connection:
        count = connection.execute(
            text("SELECT COUNT(*) FROM roles WHERE name='不能落库'")
        ).scalar_one()
    assert count == 0


# ---- 路由：字典读取与 restricted 裁剪（与 /auth/me 同口径） ----


def test_permissions_and_menus_reflect_effective_permissions(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, _ = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        login_name="dictreader", codes=("roles.read", "members.read"),
    )
    _seed_permission_dict(
        db_engine,
        [
            ("roles.read", "M 读角色"),
            ("members.read", "M 读成员"),
            ("support.approve", "M 批准支持申请"),
        ],
    )
    _seed_menus(
        db_engine,
        [
            ("menu.root", None),
            ("menu.roles", "roles.read"),
            ("menu.members", "members.read"),
            ("menu.support", "support.approve"),
        ],
    )
    perms = client.get("/api/v1/permissions")
    assert perms.status_code == 200, perms.text
    body = perms.json()
    assert body["page"]["limit"] == 20 and body["page"]["next_cursor"] is None
    assert {row["code"] for row in body["data"]} == {"roles.read", "members.read"}
    assert all(set(row) == _PERMISSION_VIEW_COLUMNS for row in body["data"])

    menus = client.get("/api/v1/menus")
    assert menus.status_code == 200, menus.text
    # 未持有的 support.approve 对应菜单必须被过滤掉
    assert {row["code"] for row in menus.json()["data"]} == {
        "menu.root",
        "menu.roles",
        "menu.members",
    }
    assert all(set(row) == _MENU_VIEW_COLUMNS for row in menus.json()["data"])


def test_restricted_session_dictionary_is_cropped(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    """挂起租户的 restricted 会话：字典与 /auth/me 一样按
    RESTRICTED_ALLOWED_PERMISSIONS 裁剪，角色端点则在权限门 403。"""
    _, _ = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        login_name="limboadmin",
        codes=("members.invite", "tenant.read", "members.read"),
        tenant_status="suspended",
    )
    _seed_permission_dict(
        db_engine,
        [
            ("members.invite", "M 邀请成员"),
            ("tenant.read", "M 读本租户元数据"),
            ("members.read", "M 读成员"),
            ("domains.read", "M 读租户域名"),
        ],
    )
    _seed_menus(
        db_engine,
        [("menu.dashboard", "tenant.read"), ("menu.members", "members.read")],
    )

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    assert me.json()["data"]["access_mode"] == "restricted"

    perms = client.get("/api/v1/permissions")
    assert perms.status_code == 200, perms.text
    assert {row["code"] for row in perms.json()["data"]} == {"tenant.read"}

    menus = client.get("/api/v1/menus")
    assert menus.status_code == 200, menus.text
    assert {row["code"] for row in menus.json()["data"]} == {"menu.dashboard"}

    # roles.read 已被裁剪 → 角色读端点同门 403（restricted 不得继续管理面）
    roles = client.get("/api/v1/roles")
    assert roles.status_code == 403, roles.text
    assert roles.json()["error"]["message"] == "权限不足"


# ---- 路由：资源授权 201/204、权限门、越租户 404 ----


def test_resource_grant_route_201_and_delete_204(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_membership, make_organization
):
    tenant, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        login_name="granter",
        codes=("resource_grants.create", "resource_grants.delete"),
    )
    member = make_membership(tenant_id=tenant["id"])
    org = make_organization(tenant_id=tenant["id"], name="授权目标", parent_id=None)
    expiry = (datetime.now(UTC) + timedelta(days=1)).replace(microsecond=0)
    payload = {
        "subject_type": "member",
        "subject_id": member["id"],
        "resource_type": "organization",
        "resource_id": org["id"],
        "actions": ["message.read"],
        "expires_at": expiry.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    created = client.post(
        "/api/v1/resource-grants", json=payload, headers=_write_headers(csrf)
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert set(data) == _GRANT_VIEW_COLUMNS
    assert data["expires_at"] == expiry.strftime("%Y-%m-%dT%H:%M:%S.000000Z")
    assert created.headers["location"] == f"/api/v1/resource-grants/{data['id']}"
    assert created.headers["etag"] == '"1"'

    removed = client.delete(
        f"/api/v1/resource-grants/{data['id']}", headers=_write_headers(csrf)
    )
    assert removed.status_code == 204, removed.text
    assert removed.content == b""
    # 已删再删 → 404
    again = client.delete(
        f"/api/v1/resource-grants/{data['id']}", headers=_write_headers(csrf)
    )
    assert again.status_code == 404, again.text
    assert again.json()["error"]["message"] == "授权不存在"


def test_resource_grant_routes_gated_and_tenant_scoped(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_membership, make_organization
):
    # 无 resource_grants.* 权限的成员：创建/撤销都在权限门 403
    _, plain_csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        login_name="grantbystander", codes=("roles.read",),
    )
    body = {
        "subject_type": "member",
        "subject_id": str(uuid.uuid4()),
        "resource_type": "organization",
        "resource_id": str(uuid.uuid4()),
        "actions": ["read"],
    }
    denied = client.post("/api/v1/resource-grants", json=body, headers=_write_headers(plain_csrf))
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["message"] == "权限不足"
    denied_delete = client.delete(
        f"/api/v1/resource-grants/{uuid.uuid4()}", headers=_write_headers(plain_csrf)
    )
    assert denied_delete.status_code == 403, denied_delete.text

    # 持权限的管理员：他租户资源统一 404 防枚举；未登记类型同文案
    tenant, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        login_name="grantadmin",
        codes=("resource_grants.create", "resource_grants.delete"),
    )
    member = make_membership(tenant_id=tenant["id"])
    foreign_org = make_organization(name="别家组织", parent_id=None)  # 自建他租户
    cross = client.post(
        "/api/v1/resource-grants",
        json={
            "subject_type": "member",
            "subject_id": member["id"],
            "resource_type": "organization",
            "resource_id": foreign_org["id"],
            "actions": ["read"],
        },
        headers=_write_headers(csrf),
    )
    assert cross.status_code == 404, cross.text
    assert cross.json()["error"]["message"] == "资源不存在"

    foreign_subject = client.post(
        "/api/v1/resource-grants",
        json={
            "subject_type": "member",
            "subject_id": str(uuid.uuid4()),
            "resource_type": "organization",
            "resource_id": str(uuid.uuid4()),
            "actions": ["read"],
        },
        headers=_write_headers(csrf),
    )
    assert foreign_subject.status_code == 404, foreign_subject.text
    assert foreign_subject.json()["error"]["message"] == "授权主体不存在"

    # subject_type 不在枚举 → 422（schema 层 Literal 拒绝）
    bad_enum = client.post(
        "/api/v1/resource-grants",
        json={**body, "subject_type": "group"},
        headers=_write_headers(csrf),
    )
    assert bad_enum.status_code == 422, bad_enum.text

    # 他租户的授权行：本租户删除同样 404
    other_member = make_membership()
    other_org = make_organization(
        tenant_id=other_member["tenant_id"], name="他组织", parent_id=None
    )
    foreign_grant = role_svc.create_resource_grant(
        other_member["tenant_id"],
        subject_type="member",
        subject_id=other_member["id"],
        resource_type="organization",
        resource_id=other_org["id"],
        actions=["read"],
        expires_at=None,
    )
    not_yours = client.delete(
        f"/api/v1/resource-grants/{foreign_grant['id']}", headers=_write_headers(csrf)
    )
    assert not_yours.status_code == 404, not_yours.text


# ---- 扩展项（记账 14）：邀请发放侧复用授权天花板 ----


def test_invitation_issuance_blocked_by_grant_ceiling(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    # 低权发放者：持 members.invite 但无 roles.create——高权角色不得经邀请发出
    tenant, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        login_name="lowinviter", codes=("members.invite",),
    )
    high_role = _seed_role(
        db_engine, tenant["id"], name="高权角色", codes=("roles.create",)
    )
    denied = _invite(client, csrf, role_ids=(high_role,))
    assert denied.status_code == 403, denied.text
    err = denied.json()["error"]
    assert err["code"] == "FORBIDDEN"
    assert err["message"] == "不能授予自己没有的权限"
    assert err["details"] == [{"field": "permission_codes", "reason": "roles.create"}]
    # 天花板拒绝发生在插入前：不残留邀请行
    with db_engine.connect() as connection:
        count = connection.execute(
            text("SELECT COUNT(*) FROM member_invitations")
        ).scalar_one()
    assert count == 0


def test_invitation_issuance_allowed_when_within_ceiling(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    # 发放者同时持有角色内的权限码 → 202（天花板放行）
    tenant, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring,
        login_name="fullinviter", codes=("members.invite", "roles.create"),
    )
    grantable_role = _seed_role(
        db_engine, tenant["id"], name="可发角色", codes=("roles.create",)
    )
    allowed = _invite(client, csrf, role_ids=(grantable_role,))
    assert allowed.status_code == 202, allowed.text
    assert allowed.json()["data"]["kind"] == "member_invitation"
    assert allowed.json()["data"]["status"] == "succeeded"


def test_create_role_duplicate_name_route_is_409(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    """POST /roles 重名 → 409 STATE_CONFLICT（roles.py:191 预检 + :119 唯一键）。

    服务层已有直调用例；这条补的是路由面：权限门/CSRF 之后 409 的对外契约。
    """

    _, csrf = _seed_operator(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="dupname",
        codes=("roles.create", "roles.read"),
    )
    body = {"name": "重复角色", "permission_codes": []}
    first = client.post("/api/v1/roles", json=body, headers=_write_headers(csrf))
    assert first.status_code == 201, first.text

    duplicate = client.post("/api/v1/roles", json=body, headers=_write_headers(csrf))
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["error"]["code"] == "STATE_CONFLICT"
