"""成员列表与修改（F02 API02）：游标分页、SM02 状态机、If-Match CAS、改权即掉线。

服务层直调覆盖迁移表每个允许边/拒绝边与兜底（rowcount CAS、IntegrityError 固定文案——
str(exc) 携带 SQL 参数绝不进 message，P2 教训）；路由层覆盖 M 会话、Origin/CSRF、
428/409/422 契约语义、Member DTO 白名单与租户隔离；钉住改权后旧会话 /auth/me 401。
"""

import uuid
from datetime import UTC, datetime

import pyotp
import pytest
from sqlalchemy import text
from totp_helpers import _totp_now

from app.modules.identity import security as sec
from app.modules.identity.services import members as mem_svc
from app.modules.identity.services.common import ServiceError

_MEMBER_COLUMNS = {"id", "display_name", "organization_id", "status", "role_ids", "version"}


def _error(excinfo) -> ServiceError:
    err = excinfo.value
    assert isinstance(err, ServiceError)
    return err


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_login(
    client,
    db_engine,
    make_tenant,
    make_user,
    mfa_keyring,
    *,
    login_name="opmgr",
    codes: tuple[str, ...] = ("members.read", "members.update"),
    tenant_status: str = "active",
):
    """种 active 成员 + 角色权限码并完成 M 登录：默认持 members.read/members.update
    （权限门补齐后路由用例过门所需）；持管理码自动配 MFA 直登（P1 管理员强制 MFA），
    codes=() 得零权限直登成员；tenant_status=suspended 得 restricted 会话
    （权限交集被裁剪）。返回 (租户, 会话 token)。"""
    from app.modules.identity.security import hash_password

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
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,'Operator','active',1)"
            ),
            {
                "tenant": tenant["id"],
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
            connection.execute(
                text(
                    "INSERT INTO member_roles (tenant_id,id,created_at,updated_at,version,"
                    " membership_id,role_id)"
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
    if mfa_secret:
        challenge = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": tenant["code"],
                "username": login_name,
                "password": "correct-password-123",
            },
            headers={"Origin": "http://testserver"},
        )
        assert challenge.status_code == 202, challenge.text
        verified = client.post(
            "/api/v1/auth/mfa/verify",
            json={
                "challenge_id": challenge.json()["data"]["challenge_id"],
                "code": _totp_now(mfa_secret),
            },
            headers={"Origin": "http://testserver"},
        )
        assert verified.status_code == 200, verified.text
    else:
        login = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": tenant["code"],
                "username": login_name,
                "password": "correct-password-123",
            },
            headers={"Origin": "http://testserver"},
        )
        assert login.status_code == 200, login.text
    operator_token = client.cookies.get("wa_session")
    assert operator_token
    return tenant, operator_token


def _login(client, tenant, login_name: str) -> str:
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": login_name,
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )
    assert login.status_code == 200, login.text
    token = client.cookies.get("wa_session")
    assert token
    return token


def _switch_token(client, token: str) -> None:
    """把测试客户端切到指定会话 token（单客户端双会话切换的核心工具）。"""
    client.cookies.clear()
    client.cookies.set("wa_session", token)


def _write_headers(csrf: str, **extra: str) -> dict[str, str]:
    return {"Origin": "http://testserver", "X-CSRF-Token": csrf, **extra}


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


def _seed_role(
    db_engine, tenant_id: str, name: str, codes: tuple[str, ...] = ()
) -> str:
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
            # 授权天花板用例的目标角色带权限码；state-machine 用例默认无码角色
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


def _bind_role(db_engine, tenant_id: str, member_id: str, role_id: str) -> None:
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO member_roles (tenant_id,id,created_at,updated_at,version,"
                " membership_id,role_id)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:i,'-','')),:now,:now,1,"
                " UNHEX(REPLACE(:m,'-','')),UNHEX(REPLACE(:r,'-','')))"
            ),
            {
                "t": tenant_id,
                "i": str(uuid.uuid4()),
                "now": _now(),
                "m": member_id,
                "r": role_id,
            },
        )


# ---- 服务层：列表分页、DTO 白名单、租户隔离 ----


def test_list_members_paginates_with_cursor_and_dto_whitelist(make_tenant, make_membership):
    tenant = make_tenant()
    for index in range(3):
        make_membership(tenant_id=tenant["id"], display_name=f"成员{index}")

    page1, cursor1 = mem_svc.list_members(tenant["id"], limit=2, cursor=None)
    assert [row["display_name"] for row in page1] == ["成员0", "成员1"]
    assert cursor1 == page1[-1]["id"]
    # Member DTO 白名单（OPENAPI-31 Member）：不序列化 tenant_id/user_id/authz_version 等内部列
    assert set(page1[0]) == _MEMBER_COLUMNS

    page2, cursor2 = mem_svc.list_members(tenant["id"], limit=2, cursor=cursor1)
    assert [row["display_name"] for row in page2] == ["成员2"]
    assert cursor2 is None
    seen = {row["id"] for row in page1} | {row["id"] for row in page2}
    assert len(seen) == 3


def test_list_members_rejects_malformed_and_unknown_cursor(make_tenant, make_membership):
    tenant = make_tenant()
    make_membership(tenant_id=tenant["id"])

    with pytest.raises(ServiceError) as malformed:
        mem_svc.list_members(tenant["id"], limit=20, cursor="not-a-uuid")
    assert (_error(malformed).code, _error(malformed).status_code) == ("INVALID_REQUEST", 400)

    with pytest.raises(ServiceError) as unknown:
        mem_svc.list_members(tenant["id"], limit=20, cursor=str(uuid.uuid4()))
    assert (_error(unknown).code, _error(unknown).status_code) == ("INVALID_REQUEST", 400)


def test_list_members_is_tenant_scoped(make_tenant, make_membership):
    mine = make_tenant()
    other = make_tenant()
    local = make_membership(tenant_id=mine["id"], display_name="我的成员")
    make_membership(tenant_id=other["id"], display_name="别家成员")

    rows, _ = mem_svc.list_members(mine["id"], limit=20, cursor=None)
    assert [row["display_name"] for row in rows] == ["我的成员"]
    assert local["id"] in {row["id"] for row in rows}


def test_list_members_assembles_bound_role_ids(make_tenant, make_membership, db_engine):
    """列表装配路径：绑 role_a+role_b 的成员经一次 IN 批取，DTO 回排序后的完整集合。"""
    tenant = make_tenant()
    role_a = _seed_role(db_engine, tenant["id"], "装配角色A")
    role_b = _seed_role(db_engine, tenant["id"], "装配角色B")
    member = make_membership(tenant_id=tenant["id"], status="active")
    _bind_role(db_engine, tenant["id"], member["id"], role_a)
    _bind_role(db_engine, tenant["id"], member["id"], role_b)

    rows, next_cursor = mem_svc.list_members(tenant["id"], limit=20, cursor=None)
    assert next_cursor is None
    assert len(rows) == 1
    assert rows[0]["id"] == member["id"]
    assert rows[0]["role_ids"] == sorted([role_a, role_b])


def test_list_members_empty_tenant_returns_empty_page(make_tenant):
    """空租户列表：data==[]、next_cursor is None。
    只能在服务层断言——路由级空列表结构上不可达：任何有效 M 会话本身
    就是本租户的一名成员，列表至少含操作者一行。"""
    tenant = make_tenant()

    rows, next_cursor = mem_svc.list_members(tenant["id"], limit=20, cursor=None)
    assert rows == []
    assert next_cursor is None


def test_member_role_and_status_changes_write_safe_audit(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
):
    tenant, _ = _seed_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="memberauditor",
        codes=("members.read", "members.update", "audit.read"),
    )
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    actor_id = client.get("/api/v1/auth/me").json()["data"]["member"]["id"]
    target = make_membership(
        tenant_id=tenant["id"],
        display_name="被审计成员",
        status="active",
    )
    role_id = _seed_role(db_engine, tenant["id"], "审计目标角色")

    response = client.patch(
        f"/api/v1/members/{target['id']}",
        json={"role_ids": [role_id], "status": "disabled"},
        headers={**_write_headers(csrf), "If-Match": '"1"'},
    )
    assert response.status_code == 200, response.text

    role_rows = client.get(
        "/api/v1/audit-logs",
        params={"action": "member.roles_changed"},
    ).json()["data"]
    status_rows = client.get(
        "/api/v1/audit-logs",
        params={"action": "member.status_changed"},
    ).json()["data"]
    assert len(role_rows) == 1 and len(status_rows) == 1
    assert role_rows[0]["actor_id"] == actor_id
    assert status_rows[0]["actor_id"] == actor_id
    assert role_rows[0]["resource_id"] == target["id"]
    assert status_rows[0]["resource_id"] == target["id"]
    assert role_rows[0]["trace_id"] == status_rows[0]["trace_id"]
    assert role_rows[0]["redacted_diff"] == {
        "before_role_ids": [],
        "after_role_ids": [role_id],
    }
    assert status_rows[0]["redacted_diff"] == {
        "before_status": "active",
        "after_status": "disabled",
    }

    empty = client.patch(
        f"/api/v1/members/{target['id']}",
        json={},
        headers={**_write_headers(csrf), "If-Match": '"2"'},
    )
    assert empty.status_code == 200, empty.text
    assert len(
        client.get(
            "/api/v1/audit-logs",
            params={"action": "member.roles_changed"},
        ).json()["data"]
    ) == 1
    assert len(
        client.get(
            "/api/v1/audit-logs",
            params={"action": "member.status_changed"},
        ).json()["data"]
    ) == 1
    renamed = client.patch(
        f"/api/v1/members/{target['id']}",
        json={"display_name": "仅改名成员"},
        headers={**_write_headers(csrf), "If-Match": '"2"'},
    )
    assert renamed.status_code == 200, renamed.text
    assert len(
        client.get(
            "/api/v1/audit-logs",
            params={"action": "member.roles_changed"},
        ).json()["data"]
    ) == 1
    assert len(
        client.get(
            "/api/v1/audit-logs",
            params={"action": "member.status_changed"},
        ).json()["data"]
    ) == 1


def test_member_audit_failure_rolls_back_member_and_roles(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
    monkeypatch,
):
    from app.modules.identity import audit

    tenant, _ = _seed_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="memberauditfail",
        codes=("members.read", "members.update"),
    )
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    target = make_membership(
        tenant_id=tenant["id"],
        display_name="不能审计成员",
        status="active",
    )
    role_id = _seed_role(db_engine, tenant["id"], "不能绑定角色")

    def fail(*args, **kwargs):
        del args, kwargs
        raise ServiceError("INTERNAL", "audit failed", status_code=500)

    monkeypatch.setattr(audit, "record_tenant_audit", fail)
    response = client.patch(
        f"/api/v1/members/{target['id']}",
        json={"role_ids": [role_id]},
        headers={**_write_headers(csrf), "If-Match": '"1"'},
    )
    assert response.status_code == 500
    with db_engine.connect() as connection:
        member = connection.execute(
            text(
                "SELECT version,authz_version FROM memberships "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:member,'-',''))"
            ),
            {"tenant": tenant["id"], "member": target["id"]},
        ).one()
        role_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM member_roles "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND membership_id=UNHEX(REPLACE(:member,'-',''))"
            ),
            {"tenant": tenant["id"], "member": target["id"]},
        ).scalar_one()
    assert tuple(member) == (1, 1)
    assert role_count == 0


# ---- 服务层：SM02 迁移表（每个允许边精确落值） ----


@pytest.mark.parametrize(
    ("current", "target"),
    [
        # invited→active 不在列：激活唯一合法边是 POST /invitations/accept（Task 4）
        ("invited", "removed"),
        ("active", "disabled"),
        ("active", "removed"),
        ("disabled", "active"),
        ("disabled", "removed"),
    ],
)
def test_sm02_allowed_edge_persists_status_and_bumps_authz(
    make_tenant, make_membership, db_engine, current, target
):
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"], status=current)

    view = mem_svc.patch_member(
        tenant["id"], member["id"], expected_version=1, changes={"status": target}
    )
    assert view["id"] == member["id"]
    assert view["status"] == target
    assert view["version"] == 2
    # 状态是授权维度：落库必须同时递增 authz_version（1→2），version CAS 同步前进
    assert _member_row(db_engine, tenant["id"], member["id"]) == (target, 2, 2)


def test_sm02_disallowed_transitions_are_state_conflict(
    make_tenant, make_membership, db_engine
):
    tenant = make_tenant()
    # invited 不允许直接停用：出边只有移除（激活走 accept，见下）
    invited = make_membership(tenant_id=tenant["id"], status="invited")
    with pytest.raises(ServiceError) as excinfo:
        mem_svc.patch_member(
            tenant["id"], invited["id"], expected_version=1, changes={"status": "disabled"}
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert "invited" in err.message and "disabled" in err.message

    # invited→active 不得经 PATCH：唯一激活路径是接受有效邀请（Task 4 accept），
    # 拒绝文案直接指路
    with pytest.raises(ServiceError) as excinfo:
        mem_svc.patch_member(
            tenant["id"], invited["id"], expected_version=1, changes={"status": "active"}
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "邀请成员须经 accept 激活"

    # 停用成员不能被打回 invited（SM02 无此出边）
    disabled = make_membership(tenant_id=tenant["id"], status="disabled")
    with pytest.raises(ServiceError) as excinfo:
        mem_svc.patch_member(
            tenant["id"], disabled["id"], expected_version=1, changes={"status": "invited"}
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("STATE_CONFLICT", 409)

    # 两条拒绝均未落库：invited 行保持原状
    assert _member_row(db_engine, tenant["id"], invited["id"]) == ("invited", 1, 1)


def test_removed_member_rejects_any_further_patch(make_tenant, make_membership, db_engine):
    """removed 是终态：不复活、不改写资料——对 removed 再 patch 一律 409。"""
    tenant = make_tenant()
    removed = make_membership(tenant_id=tenant["id"], status="removed")

    with pytest.raises(ServiceError) as revive:
        mem_svc.patch_member(
            tenant["id"], removed["id"], expected_version=1, changes={"status": "active"}
        )
    assert (_error(revive).code, _error(revive).status_code) == ("STATE_CONFLICT", 409)

    with pytest.raises(ServiceError) as rename:
        mem_svc.patch_member(
            tenant["id"], removed["id"], expected_version=1, changes={"display_name": "改名"}
        )
    err = _error(rename)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    # 终态行不被改写：status/version/authz_version 保持原值
    assert _member_row(db_engine, tenant["id"], removed["id"]) == ("removed", 1, 1)


# ---- 服务层：改权即掉线的写侧分界（status/role_ids 递增，display_name 不递增） ----


def test_patch_display_name_only_keeps_authz_version(make_tenant, make_membership, db_engine):
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"], status="active")

    view = mem_svc.patch_member(
        tenant["id"], member["id"], expected_version=1, changes={"display_name": "新名字"}
    )
    assert view["display_name"] == "新名字"
    assert view["version"] == 2
    # 仅展示名变更：version 前进但 authz_version 钉在 1——旧会话不得被误杀
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("active", 2, 1)


def test_patch_role_ids_replaces_rows_and_bumps_authz(
    make_tenant, make_membership, db_engine
):
    tenant = make_tenant()
    role_a = _seed_role(db_engine, tenant["id"], "角色A")
    role_b = _seed_role(db_engine, tenant["id"], "角色B")
    member = make_membership(tenant_id=tenant["id"], status="active")
    _bind_role(db_engine, tenant["id"], member["id"], role_a)

    # 整表替换语义：输入含重复值也收敛为唯一集合
    view = mem_svc.patch_member(
        tenant["id"], member["id"], expected_version=1, changes={"role_ids": [role_b, role_b]}
    )
    assert view["role_ids"] == [role_b]
    assert view["version"] == 2
    assert _bound_role_ids(db_engine, tenant["id"], member["id"]) == [role_b]
    # 角色集是授权维度：authz_version 1→2，旧持有 A 的会话随之失效
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("active", 2, 2)


def test_patch_status_and_display_name_together_single_write(
    make_tenant, make_membership, db_engine
):
    """一次 PATCH 同改状态与资料：单条 UPDATE 同时落两个字段，version/authz 各 +1。"""
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"], status="active")

    view = mem_svc.patch_member(
        tenant["id"],
        member["id"],
        expected_version=1,
        changes={"status": "disabled", "display_name": "停用中"},
    )
    assert (view["status"], view["display_name"], view["version"]) == ("disabled", "停用中", 2)
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("disabled", 2, 2)


def test_patch_same_status_bumps_version_without_authz(
    make_tenant, make_membership, db_engine
):
    """同值 status（active→active）不是状态迁移：version+1 但 authz_version 钉住不动。"""
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"], status="active")

    view = mem_svc.patch_member(
        tenant["id"], member["id"], expected_version=1, changes={"status": "active"}
    )
    assert view["status"] == "active"
    assert view["version"] == 2
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("active", 2, 1)


def test_patch_same_role_ids_bumps_version_keeps_bindings(
    make_tenant, make_membership, db_engine
):
    """同值 role_ids 集合不是改权：version+1、authz 不动、绑定行原样不重写。"""
    tenant = make_tenant()
    role_a = _seed_role(db_engine, tenant["id"], "同值角色")
    member = make_membership(tenant_id=tenant["id"], status="active")
    _bind_role(db_engine, tenant["id"], member["id"], role_a)

    view = mem_svc.patch_member(
        tenant["id"], member["id"], expected_version=1, changes={"role_ids": [role_a]}
    )
    assert view["role_ids"] == [role_a]
    assert view["version"] == 2
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("active", 2, 1)
    assert _bound_role_ids(db_engine, tenant["id"], member["id"]) == [role_a]


def test_patch_empty_role_ids_clears_bindings_and_bumps_authz(
    make_tenant, make_membership, db_engine
):
    """role_ids: [] 是 schemas 对外承诺的清空用法（空集跳过角色存在性查询）：
    绑定行删净 + authz 递增——集合实际变化，旧会话应失效。"""
    tenant = make_tenant()
    role_a = _seed_role(db_engine, tenant["id"], "待清角色A")
    role_b = _seed_role(db_engine, tenant["id"], "待清角色B")
    member = make_membership(tenant_id=tenant["id"], status="active")
    _bind_role(db_engine, tenant["id"], member["id"], role_a)
    _bind_role(db_engine, tenant["id"], member["id"], role_b)

    view = mem_svc.patch_member(
        tenant["id"], member["id"], expected_version=1, changes={"role_ids": []}
    )
    assert view["role_ids"] == []
    assert view["version"] == 2
    assert _bound_role_ids(db_engine, tenant["id"], member["id"]) == []
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("active", 2, 2)


# ---- 服务层：CAS（预检 409 与 rowcount 兜底 409 两条路） ----


def test_patch_stale_version_is_version_conflict(make_tenant, make_membership, db_engine):
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"])

    with pytest.raises(ServiceError) as excinfo:
        mem_svc.patch_member(
            tenant["id"], member["id"], expected_version=99, changes={"display_name": "x"}
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("VERSION_CONFLICT", 409)
    assert err.details == [{"field": "version", "reason": "stale"}]
    # 预检拦下后不落任何写入
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("invited", 1, 1)


def test_patch_rowcount_cas_backstop_is_version_conflict(
    make_tenant, make_membership, db_engine, monkeypatch
):
    """抹掉读侧版本预检，把用例推进到 UPDATE ... WHERE version=:expected 的 rowcount 兜底：
    并发窗口里他者先改写时 rowcount=0，必须 409 且不落写。"""
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"])
    monkeypatch.setattr(mem_svc, "_require_version", lambda *args, **kwargs: None)

    with pytest.raises(ServiceError) as excinfo:
        mem_svc.patch_member(
            tenant["id"], member["id"], expected_version=99, changes={"display_name": "x"}
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("VERSION_CONFLICT", 409)
    assert err.details == [{"field": "version", "reason": "stale"}]
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("invited", 1, 1)


# ---- 服务层：role_ids / organization_id 作用域校验与完整性兜底 ----


def test_patch_role_ids_cross_tenant_and_missing_are_422(make_tenant, make_membership, db_engine):
    tenant = make_tenant()
    other = make_tenant()
    foreign_role = _seed_role(db_engine, other["id"], "别家角色")
    member = make_membership(tenant_id=tenant["id"], status="active")

    with pytest.raises(ServiceError) as cross:
        mem_svc.patch_member(
            tenant["id"], member["id"], expected_version=1, changes={"role_ids": [foreign_role]}
        )
    err = _error(cross)
    assert (err.code, err.status_code) == ("VALIDATION_FAILED", 422)
    assert err.message == "role_ids 含非本租户角色"

    with pytest.raises(ServiceError) as ghost:
        mem_svc.patch_member(
            tenant["id"],
            member["id"],
            expected_version=1,
            changes={"role_ids": [str(uuid.uuid4())]},
        )
    assert (_error(ghost).code, _error(ghost).status_code) == ("VALIDATION_FAILED", 422)
    # 越权角色不落库：member_roles 保持为空
    assert _bound_role_ids(db_engine, tenant["id"], member["id"]) == []


def test_patch_organization_id_set_unbind_and_scope(
    make_tenant, make_organization, make_membership, db_engine
):
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="部门", parent_id=None)
    other = make_tenant()
    foreign = make_organization(tenant_id=other["id"], name="别家部门", parent_id=None)
    member = make_membership(tenant_id=tenant["id"], status="active")

    bound = mem_svc.patch_member(
        tenant["id"],
        member["id"],
        expected_version=1,
        changes={"organization_id": org["id"]},
    )
    assert bound["organization_id"] == org["id"]
    assert bound["version"] == 2
    # 组织归属不是授权维度（权限来自角色）：authz_version 不动
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("active", 2, 1)

    unbound = mem_svc.patch_member(
        tenant["id"],
        member["id"],
        expected_version=2,
        changes={"organization_id": None},
    )
    assert unbound["organization_id"] is None
    assert unbound["version"] == 3

    with pytest.raises(ServiceError) as ghost:
        mem_svc.patch_member(
            tenant["id"],
            member["id"],
            expected_version=3,
            changes={"organization_id": str(uuid.uuid4())},
        )
    assert (_error(ghost).code, _error(ghost).status_code) == ("RESOURCE_NOT_FOUND", 404)

    with pytest.raises(ServiceError) as cross:
        mem_svc.patch_member(
            tenant["id"],
            member["id"],
            expected_version=3,
            changes={"organization_id": foreign["id"]},
        )
    assert (_error(cross).code, _error(cross).status_code) == ("RESOURCE_NOT_FOUND", 404)


def test_patch_org_deleted_race_integrity_fallback_keeps_fixed_message(
    make_tenant, make_organization, make_membership, monkeypatch, db_engine
):
    """预检通过但落库时组织已被并发删除：FK IntegrityError 兜底必须回固定 404 文案，
    绝不携带 str(exc)（含 SQL 参数）。"""
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="将删", parent_id=None)
    member = make_membership(tenant_id=tenant["id"], status="active")
    monkeypatch.setattr(mem_svc, "_assert_org_exists", lambda *args, **kwargs: None)
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "DELETE FROM organizations WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                " AND id=UNHEX(REPLACE(:o,'-',''))"
            ),
            {"t": tenant["id"], "o": org["id"]},
        )

    with pytest.raises(ServiceError) as excinfo:
        mem_svc.patch_member(
            tenant["id"],
            member["id"],
            expected_version=1,
            changes={"organization_id": org["id"]},
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("RESOURCE_NOT_FOUND", 404)
    assert err.message == "组织不存在"
    assert "IntegrityError" not in err.message
    assert "1452" not in err.message
    assert "fk_" not in err.message


# ---- 服务层：字段与租户边界 ----


def test_patch_blank_display_name_is_invalid_request(make_tenant, make_membership):
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"])

    with pytest.raises(ServiceError) as excinfo:
        mem_svc.patch_member(
            tenant["id"], member["id"], expected_version=1, changes={"display_name": "   "}
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("INVALID_REQUEST", 400)


def test_patch_empty_changes_is_read_only(make_tenant, make_membership, db_engine):
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"])

    view = mem_svc.patch_member(tenant["id"], member["id"], expected_version=1, changes={})
    assert view["version"] == 1
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("invited", 1, 1)


def test_patch_rejects_unknown_change_key(make_tenant, make_membership):
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"])

    with pytest.raises(ServiceError) as excinfo:
        mem_svc.patch_member(
            tenant["id"], member["id"], expected_version=1, changes={"user_id": "x"}
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == ("INVALID_REQUEST", 400)


def test_patch_missing_and_cross_tenant_member_is_404(make_tenant, make_membership):
    mine = make_tenant()
    other = make_tenant()
    make_membership(tenant_id=other["id"])

    with pytest.raises(ServiceError) as missing:
        mem_svc.patch_member(
            mine["id"], str(uuid.uuid4()), expected_version=1, changes={"display_name": "x"}
        )
    assert (_error(missing).code, _error(missing).status_code) == ("RESOURCE_NOT_FOUND", 404)

    foreign = make_membership(tenant_id=other["id"])
    with pytest.raises(ServiceError) as cross:
        mem_svc.patch_member(
            mine["id"], foreign["id"], expected_version=1, changes={"display_name": "偷改"}
        )
    assert (_error(cross).code, _error(cross).status_code) == ("RESOURCE_NOT_FOUND", 404)


# ---- 路由：M 会话与 CSRF/Origin ----


def test_routes_require_m_session(client):
    list_resp = client.get("/api/v1/members")
    assert list_resp.status_code == 401
    assert list_resp.json()["error"]["code"] == "AUTH_REQUIRED"

    patch_resp = client.patch(
        f"/api/v1/members/{uuid.uuid4()}",
        json={"display_name": "x"},
        headers={"If-Match": '"1"'},
    )
    assert patch_resp.status_code == 401
    assert patch_resp.json()["error"]["code"] == "AUTH_REQUIRED"


def test_patch_requires_origin_and_csrf(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, operator_token = _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)
    target = str(uuid.uuid4())

    no_origin = client.patch(f"/api/v1/members/{target}", json={"display_name": "x"})
    assert no_origin.status_code == 403
    assert no_origin.json()["error"]["code"] == "FORBIDDEN"

    no_token = client.patch(
        f"/api/v1/members/{target}",
        json={"display_name": "x"},
        headers={"Origin": "http://testserver"},
    )
    assert no_token.status_code == 403

    bad_token = client.patch(
        f"/api/v1/members/{target}",
        json={"display_name": "x"},
        headers={"Origin": "http://testserver", "X-CSRF-Token": "wrong"},
    )
    assert bad_token.status_code == 403
    assert operator_token  # 会话存在时失败只能来自 CSRF/Origin，而非未登录


# ---- 路由：If-Match 前置与状态冲突 ----


def test_patch_if_match_preconditions_and_success(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_membership
):
    tenant, operator_token = _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)
    member = make_membership(tenant_id=tenant["id"], status="active", display_name="旧名")
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]

    missing = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"display_name": "新名"},
        headers=_write_headers(csrf),
    )
    assert missing.status_code == 428
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    stale = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"display_name": "新名"},
        headers=_write_headers(csrf, **{"If-Match": '"99"'}),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
    assert stale.json()["error"]["details"] == [{"field": "version", "reason": "stale"}]

    malformed = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"display_name": "新名"},
        headers=_write_headers(csrf, **{"If-Match": "version-one"}),
    )
    assert malformed.status_code == 400
    assert malformed.json()["error"]["code"] == "INVALID_REQUEST"

    renamed = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"display_name": "新名"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert renamed.status_code == 200, renamed.text
    data = renamed.json()["data"]
    assert set(data) == _MEMBER_COLUMNS
    assert data["display_name"] == "新名"
    assert data["status"] == "active"
    assert data["version"] == 2
    assert renamed.headers["etag"] == '"2"'
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("active", 2, 1)
    assert operator_token


def test_patch_illegal_transition_route_409_state_conflict(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_membership
):
    tenant, _ = _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)
    invited = make_membership(tenant_id=tenant["id"], status="invited")
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]

    resp = client.patch(
        f"/api/v1/members/{invited['id']}",
        json={"status": "disabled"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "STATE_CONFLICT"

    # 邀请成员经 PATCH 激活同样 409，文案端到端指路 accept（拒绝后 version 不动，仍 '"1"））
    activate = client.patch(
        f"/api/v1/members/{invited['id']}",
        json={"status": "active"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert activate.status_code == 409
    assert activate.json()["error"]["code"] == "STATE_CONFLICT"
    assert activate.json()["error"]["message"] == "邀请成员须经 accept 激活"


def test_patch_missing_member_route_404(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]

    resp = client.patch(
        f"/api/v1/members/{uuid.uuid4()}",
        json={"display_name": "x"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_patch_request_body_validation_422(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_membership
):
    tenant, _ = _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)
    member = make_membership(tenant_id=tenant["id"], status="active")
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]

    unknown_field = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"enabled": False},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert unknown_field.status_code == 422
    assert unknown_field.json()["error"]["code"] == "VALIDATION_FAILED"

    null_display = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"display_name": None},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert null_display.status_code == 422

    null_status = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"status": None},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert null_status.status_code == 422

    null_roles = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"role_ids": None},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert null_roles.status_code == 422

    # OPENAPI PatchMemberRequest 有 contact_phone，但加密方案未获批准（DEC 未决）：
    # 本轮请求白名单不含该字段，显式提交按额外字段 422 拒绝——登记为已知契约缺口
    contact_phone = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"contact_phone": "13800000000"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert contact_phone.status_code == 422


# ---- 路由：GET /members 信封、分页与参数 ----


def test_get_members_route_envelope_pagination_and_scope(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_membership
):
    tenant, _ = _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)
    make_membership(tenant_id=tenant["id"], display_name="同事甲")
    make_membership(tenant_id=tenant["id"], display_name="同事乙")
    other = make_tenant()
    make_membership(tenant_id=other["id"], display_name="别家成员")

    listed = client.get("/api/v1/members")
    assert listed.status_code == 200
    payload = listed.json()
    assert payload["page"] == {"limit": 20, "next_cursor": None}
    assert payload["trace_id"]
    # 登录操作者 + 两位同事；别家租户成员不得出现
    names = [row["display_name"] for row in payload["data"]]
    assert names.count("别家成员") == 0
    assert len(payload["data"]) == 3
    for row in payload["data"]:
        assert set(row) == _MEMBER_COLUMNS

    first_page = client.get("/api/v1/members", params={"limit": 2})
    assert first_page.status_code == 200
    body = first_page.json()
    assert len(body["data"]) == 2
    next_cursor = body["page"]["next_cursor"]
    assert next_cursor == body["data"][-1]["id"]

    second_page = client.get("/api/v1/members", params={"limit": 2, "cursor": next_cursor})
    assert second_page.status_code == 200
    seen = {row["id"] for row in body["data"]} | {
        row["id"] for row in second_page.json()["data"]
    }
    assert len(seen) == 3
    assert second_page.json()["page"]["next_cursor"] is None

    bad_cursor = client.get("/api/v1/members", params={"cursor": "nope"})
    assert bad_cursor.status_code == 400
    assert bad_cursor.json()["error"]["code"] == "INVALID_REQUEST"

    bad_limit = client.get("/api/v1/members", params={"limit": 0})
    assert bad_limit.status_code == 422
    assert bad_limit.json()["error"]["code"] == "VALIDATION_FAILED"


# ---- 路由：改权即掉线（写侧钉住；P2 读侧已有 authz_version 比对） ----


def test_status_change_invalidates_old_session_display_name_does_not(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_membership
):
    """同一目标成员先后两次 PATCH：
    ① 仅 display_name——旧会话 /auth/me 仍 200（不递增 authz_version 的钉子，
      同时证明本用例的 token 切换机制真实有效，杜绝 401 断言空过）；
    ② status 变更——旧会话下一次 /auth/me 必须 401（改权即掉线写侧）。"""
    from app.modules.identity.security import hash_password

    tenant, operator_token = _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)
    victim_user = make_user(password_hash=hash_password("correct-password-123"))
    victim = make_membership(
        tenant_id=tenant["id"],
        user_id=victim_user["id"],
        login_name="victim",
        display_name="目标成员",
        status="active",
    )
    victim_token = _login(client, tenant, "victim")
    assert client.get("/api/v1/auth/me").status_code == 200

    # 切回操作者发起 ①：仅改展示名
    _switch_token(client, operator_token)
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    renamed = client.patch(
        f"/api/v1/members/{victim['id']}",
        json={"display_name": "改名不掉线"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["data"]["display_name"] == "改名不掉线"
    assert _member_row(db_engine, tenant["id"], victim["id"]) == ("active", 2, 1)

    _switch_token(client, victim_token)
    assert client.get("/api/v1/auth/me").status_code == 200

    # 切回操作者发起 ②：status active→disabled → 掉线
    _switch_token(client, operator_token)
    disabled = client.patch(
        f"/api/v1/members/{victim['id']}",
        json={"status": "disabled"},
        headers=_write_headers(csrf, **{"If-Match": '"2"'}),
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["data"]["status"] == "disabled"
    assert _member_row(db_engine, tenant["id"], victim["id"]) == ("disabled", 3, 2)

    _switch_token(client, victim_token)
    assert client.get("/api/v1/auth/me").status_code == 401


def test_role_change_invalidates_old_session(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_membership
):
    """role_ids 替换同样是改权：目标成员旧会话下一次 /auth/me 401。"""
    from app.modules.identity.security import hash_password

    tenant, operator_token = _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)
    role_b = _seed_role(db_engine, tenant["id"], "新角色")
    victim_user = make_user(password_hash=hash_password("correct-password-123"))
    victim = make_membership(
        tenant_id=tenant["id"],
        user_id=victim_user["id"],
        login_name="rolesync",
        status="active",
    )
    victim_token = _login(client, tenant, "rolesync")
    assert client.get("/api/v1/auth/me").status_code == 200

    _switch_token(client, operator_token)
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    patched = client.patch(
        f"/api/v1/members/{victim['id']}",
        json={"role_ids": [role_b]},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["data"]["role_ids"] == [role_b]
    assert _member_row(db_engine, tenant["id"], victim["id"]) == ("active", 2, 2)
    assert _bound_role_ids(db_engine, tenant["id"], victim["id"]) == [role_b]

    _switch_token(client, victim_token)
    assert client.get("/api/v1/auth/me").status_code == 401


# ---- 路由/服务：权限门（members.read/update）与改权授权天花板（HIGH-1） ----


def test_members_endpoints_gated_by_permission_codes(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_membership
):
    # 零权限成员（直登）：读/改都在权限门前 403，目标行零写入
    tenant, _ = _seed_login(
        client, db_engine, make_tenant, make_user, mfa_keyring, codes=()
    )
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    member = make_membership(tenant_id=tenant["id"], display_name="原名")
    listed = client.get("/api/v1/members")
    assert listed.status_code == 403, listed.text
    assert listed.json()["error"] == {
        "code": "FORBIDDEN",
        "message": "权限不足",
        "details": None,
    }
    patched = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"display_name": "偷改"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert patched.status_code == 403, patched.text
    assert patched.json()["error"]["message"] == "权限不足"
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("invited", 1, 1)

    # 只持 members.read（非管理码直登）：读 200，写仍 403
    read_tenant, _ = _seed_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="mreader",
        codes=("members.read",),
    )
    make_membership(tenant_id=read_tenant["id"])
    read_csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    allowed_read = client.get("/api/v1/members")
    assert allowed_read.status_code == 200, allowed_read.text
    assert len(allowed_read.json()["data"]) >= 1
    denied_write = client.patch(
        f"/api/v1/members/{uuid.uuid4()}",
        json={"display_name": "x"},
        headers=_write_headers(read_csrf, **{"If-Match": '"1"'}),
    )
    assert denied_write.status_code == 403, denied_write.text
    assert denied_write.json()["error"]["message"] == "权限不足"

    # restricted 会话：持 members.read/update 但租户 suspended——交集裁剪后同门 403
    _seed_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="limbomgr",
        codes=("members.read", "members.update"),
        tenant_status="suspended",
    )
    restricted = client.get("/api/v1/members")
    assert restricted.status_code == 403, restricted.text
    assert restricted.json()["error"]["message"] == "权限不足"


def test_patch_role_ids_grant_ceiling_route(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_membership
):
    # 持 members.update 但缺目标角色权限码：role_ids 变更 403，member_roles 零写入
    tenant, _ = _seed_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="updater",
        codes=("members.update",),
    )
    admin_role = _seed_role(
        db_engine, tenant["id"], "管理员角色", codes=("members.invite", "tenant.update")
    )
    member = make_membership(tenant_id=tenant["id"])
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    denied = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"role_ids": [admin_role]},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert denied.status_code == 403, denied.text
    err = denied.json()["error"]
    assert err["code"] == "FORBIDDEN"
    assert err["message"] == "不能授予自己没有的权限"
    assert err["details"] == [
        {"field": "permission_codes", "reason": "members.invite"},
        {"field": "permission_codes", "reason": "tenant.update"},
    ]
    assert _bound_role_ids(db_engine, tenant["id"], member["id"]) == []
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("invited", 1, 1)

    # 非授权字段不走天花板：display_name 在同权限门下照常 200
    renamed = client.patch(
        f"/api/v1/members/{member['id']}",
        json={"display_name": "改名放行"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert renamed.status_code == 200, renamed.text

    # 全权操作者：持有目标角色全部权限码 → 200 且绑定落库
    full_tenant, _ = _seed_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="fullmgr",
        codes=("members.update", "members.invite", "tenant.update"),
    )
    grantable = _seed_role(
        db_engine,
        full_tenant["id"],
        "可授角色",
        codes=("members.invite", "tenant.update"),
    )
    target = make_membership(tenant_id=full_tenant["id"])
    full_csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    allowed = client.patch(
        f"/api/v1/members/{target['id']}",
        json={"role_ids": [grantable]},
        headers=_write_headers(full_csrf, **{"If-Match": '"1"'}),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["role_ids"] == [grantable]
    assert _bound_role_ids(db_engine, full_tenant["id"], target["id"]) == [grantable]


def test_patch_member_role_ids_ceiling_service(make_tenant, make_membership, db_engine):
    # 服务层直调：未传权限集按零权限 fail-closed——带码角色 403、零写入
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"])
    coded_role = _seed_role(
        db_engine, tenant["id"], "带码角色", codes=("members.invite",)
    )
    with pytest.raises(ServiceError) as excinfo:
        mem_svc.patch_member(
            tenant["id"],
            member["id"],
            expected_version=1,
            changes={"role_ids": [coded_role]},
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("FORBIDDEN", 403)
    assert err.message == "不能授予自己没有的权限"
    assert err.details == [{"field": "permission_codes", "reason": "members.invite"}]
    assert _bound_role_ids(db_engine, tenant["id"], member["id"]) == []
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("invited", 1, 1)

    # 传入足额权限集（路由传会话有效权限集的直调等价）→ 绑定落库、authz 掉线递增
    view = mem_svc.patch_member(
        tenant["id"],
        member["id"],
        expected_version=1,
        changes={"role_ids": [coded_role]},
        actor_permissions={"members.invite"},
    )
    assert view["role_ids"] == [coded_role]
    assert _bound_role_ids(db_engine, tenant["id"], member["id"]) == [coded_role]
    assert _member_row(db_engine, tenant["id"], member["id"]) == ("invited", 2, 2)
