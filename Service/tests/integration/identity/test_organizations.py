"""组织树服务与路由（F02 API02）：O2 单根/同父同名、防环移动、If-Match CAS、被引用停用。

服务层直调覆盖分支与兜底（含唯一键 IntegrityError 固定文案，不打 str(exc)——P2 教训）；
路由层覆盖 M 会话、Origin/CSRF、428/409/422 契约语义与租户隔离。
"""

import uuid

import pyotp
import pytest
from sqlalchemy import text
from totp_helpers import _totp_now

from app.modules.identity import security as sec
from app.modules.identity.services import organizations as org_svc
from app.modules.identity.services.common import ServiceError


def _error(excinfo) -> ServiceError:
    err = excinfo.value
    assert isinstance(err, ServiceError)
    return err


def _seed_login(
    client,
    db_engine,
    make_tenant,
    make_user,
    mfa_keyring,
    *,
    login_name="orgmgr",
    codes: tuple[str, ...] = ("organizations.read", "organizations.create", "organizations.update"),
):
    """种 active 成员 + 角色权限码并完成 M 登录：默认持 organizations.read/create/update
    （权限门补齐后路由用例过门所需）；持管理码自动配 MFA 直登（P1 管理员强制 MFA），
    codes=() 得零权限直登成员。返回 (租户, CSRF)。"""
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
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,'Org Manager','active',1)"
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
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    return tenant, csrf


def _write_headers(csrf: str, **extra: str) -> dict[str, str]:
    return {"Origin": "http://testserver", "X-CSRF-Token": csrf, **extra}


# ---- 服务层：创建（O2 单根 / 同父同名 / 父缺失 / IntegrityError 兜底） ----


def test_create_root_then_child_returns_dto_and_lists(make_tenant):
    tenant = make_tenant()

    root = org_svc.create_organization(
        tenant["id"], name="总部", kind="department", parent_id=None
    )
    assert root["parent_id"] is None
    assert root["enabled"] is True
    assert root["version"] == 1

    child = org_svc.create_organization(
        tenant["id"], name="销售部", kind="agency", parent_id=root["id"]
    )
    assert child["parent_id"] == root["id"]
    assert child["kind"] == "agency"

    rows, next_cursor = org_svc.list_organizations(tenant["id"], limit=20, cursor=None)
    assert {row["id"] for row in rows} == {root["id"], child["id"]}
    assert next_cursor is None


def test_second_root_rejected_by_precheck_with_friendly_message(make_tenant, make_organization):
    tenant = make_tenant()
    make_organization(tenant_id=tenant["id"], name="既有根", parent_id=None)

    with pytest.raises(ServiceError) as excinfo:
        org_svc.create_organization(
            tenant["id"], name="第二个根", kind="department", parent_id=None
        )
    err = _error(excinfo)
    assert err.code == "STATE_CONFLICT"
    assert err.status_code == 409
    assert err.message == "该租户已有根组织"


def test_second_root_integrity_fallback_keeps_fixed_message(
    make_tenant, make_organization, monkeypatch
):
    """预检通过但并发抢先落库：唯一键兜底必须回固定文案，绝不携带 str(IntegrityError)。"""
    tenant = make_tenant()
    make_organization(tenant_id=tenant["id"], name="既有根", parent_id=None)
    # 抹掉预检，把用例推进到 INSERT 撞 uq_organizations_single_root 的 TOCTOU 分支
    monkeypatch.setattr(org_svc, "_existing_root_id", lambda *args, **kwargs: None)

    with pytest.raises(ServiceError) as excinfo:
        org_svc.create_organization(
            tenant["id"], name="第二个根", kind="department", parent_id=None
        )
    err = _error(excinfo)
    assert err.code == "STATE_CONFLICT"
    assert err.status_code == 409
    assert err.message == "该租户已有根组织"
    # str(IntegrityError) 携带 SQL 参数（含键值），泄漏教训不允许复现
    assert "IntegrityError" not in err.message
    assert "uq_" not in err.message
    assert "1062" not in err.message


def test_duplicate_sibling_name_rejected_by_precheck(make_tenant, make_organization):
    tenant = make_tenant()
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)
    make_organization(tenant_id=tenant["id"], name="销售", parent_id=root["id"])

    with pytest.raises(ServiceError) as excinfo:
        org_svc.create_organization(
            tenant["id"], name="销售", kind="department", parent_id=root["id"]
        )
    err = _error(excinfo)
    assert err.code == "STATE_CONFLICT"
    assert err.status_code == 409
    assert err.message == "同一父组织下已存在同名组织"


def test_duplicate_sibling_name_integrity_fallback_keeps_fixed_message(
    make_tenant, make_organization, monkeypatch
):
    tenant = make_tenant()
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)
    make_organization(tenant_id=tenant["id"], name="销售", parent_id=root["id"])
    monkeypatch.setattr(org_svc, "_sibling_exists", lambda *args, **kwargs: False)

    with pytest.raises(ServiceError) as excinfo:
        org_svc.create_organization(
            tenant["id"], name="销售", kind="department", parent_id=root["id"]
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "同一父组织下已存在同名组织"
    assert "IntegrityError" not in err.message


def test_create_with_missing_parent_is_404(make_tenant):
    tenant = make_tenant()
    ghost = str(uuid.uuid4())

    with pytest.raises(ServiceError) as excinfo:
        org_svc.create_organization(
            tenant["id"], name="孤儿", kind="department", parent_id=ghost
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("RESOURCE_NOT_FOUND", 404)
    assert err.message == "父组织不存在"


def test_create_cross_tenant_parent_is_404(make_tenant, make_organization):
    """父组织必须同租户：他租户的组织不可见，统一 404 防枚举。"""
    mine = make_tenant()
    other = make_tenant()
    foreign = make_organization(tenant_id=other["id"], name="别家", parent_id=None)

    with pytest.raises(ServiceError) as excinfo:
        org_svc.create_organization(
            mine["id"], name="挂别家", kind="department", parent_id=foreign["id"]
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("RESOURCE_NOT_FOUND", 404)


def test_create_rejects_blank_and_oversized_name(make_tenant):
    tenant = make_tenant()
    with pytest.raises(ServiceError) as blank:
        org_svc.create_organization(tenant["id"], name="   ", kind="department", parent_id=None)
    assert (_error(blank).code, _error(blank).status_code) == ("INVALID_REQUEST", 400)

    with pytest.raises(ServiceError) as long_name:
        org_svc.create_organization(
            tenant["id"], name="组" * 81, kind="department", parent_id=None
        )
    assert (_error(long_name).code, _error(long_name).status_code) == (
        "INVALID_REQUEST",
        400,
    )


# ---- 服务层：移动防环（真环 / 自身 / 后代 / 单根槽位） ----


def test_move_onto_descendant_rejected(make_tenant, make_organization):
    tenant = make_tenant()
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)
    child = make_organization(tenant_id=tenant["id"], name="子", parent_id=root["id"])

    with pytest.raises(ServiceError) as excinfo:
        org_svc.update_organization(
            tenant["id"],
            root["id"],
            expected_version=1,
            changes={"parent_id": child["id"]},
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert "自身或其后代" in err.message


def test_move_onto_self_rejected(make_tenant, make_organization):
    tenant = make_tenant()
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)

    with pytest.raises(ServiceError) as excinfo:
        org_svc.update_organization(
            tenant["id"],
            root["id"],
            expected_version=1,
            changes={"parent_id": root["id"]},
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert "自身或其后代" in err.message


def test_preexisting_data_cycle_detected(make_tenant, make_organization, db_engine):
    """人为构造 A→B→A 真环（绕过服务层），父链上溯必须发现数据侧自环并拒绝。"""
    tenant = make_tenant()
    node_a = make_organization(tenant_id=tenant["id"], name="A", parent_id=None)
    node_b = make_organization(tenant_id=tenant["id"], name="B", parent_id=node_a["id"])
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE organizations SET parent_id=UNHEX(REPLACE(:b,'-',''))"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                " AND id=UNHEX(REPLACE(:a,'-',''))"
            ),
            {"b": node_b["id"], "t": tenant["id"], "a": node_a["id"]},
        )

    with pytest.raises(ServiceError) as excinfo:
        org_svc.create_organization(
            tenant["id"], name="C", kind="department", parent_id=node_a["id"]
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert "父链成环" in err.message


def test_move_child_to_root_rejected_when_root_slot_taken(make_tenant, make_organization):
    tenant = make_tenant()
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)
    child = make_organization(tenant_id=tenant["id"], name="子", parent_id=root["id"])

    with pytest.raises(ServiceError) as excinfo:
        org_svc.update_organization(
            tenant["id"],
            child["id"],
            expected_version=1,
            changes={"parent_id": None},
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "该租户已有根组织"


def test_move_to_missing_parent_is_404(make_tenant, make_organization):
    tenant = make_tenant()
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)

    with pytest.raises(ServiceError) as excinfo:
        org_svc.update_organization(
            tenant["id"],
            root["id"],
            expected_version=1,
            changes={"parent_id": str(uuid.uuid4())},
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("RESOURCE_NOT_FOUND", 404)


# ---- 服务层：CAS 与字段更新 ----


def test_update_rename_bumps_version(make_tenant, make_organization):
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="旧名", parent_id=None)

    view = org_svc.update_organization(
        tenant["id"], org["id"], expected_version=1, changes={"name": "新名"}
    )
    assert view["name"] == "新名"
    assert view["version"] == 2
    assert view["id"] == org["id"]


def test_update_stale_version_is_version_conflict(make_tenant, make_organization):
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="名", parent_id=None)

    with pytest.raises(ServiceError) as excinfo:
        org_svc.update_organization(
            tenant["id"], org["id"], expected_version=99, changes={"name": "新"}
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("VERSION_CONFLICT", 409)
    assert err.details == [{"field": "version", "reason": "stale"}]


def test_update_rename_into_sibling_conflict(make_tenant, make_organization):
    tenant = make_tenant()
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)
    make_organization(tenant_id=tenant["id"], name="销售", parent_id=root["id"])
    target = make_organization(tenant_id=tenant["id"], name="市调", parent_id=root["id"])

    with pytest.raises(ServiceError) as excinfo:
        org_svc.update_organization(
            tenant["id"],
            target["id"],
            expected_version=1,
            changes={"name": "销售"},
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "同一父组织下已存在同名组织"


def test_move_child_between_parents_persists(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_organization
):
    """成功移动路径：子组织从父 A 移到父 B——parent_id 落新值、version+1，断言精确值。"""
    tenant, csrf = _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)
    parent_a = make_organization(tenant_id=tenant["id"], name="一部", parent_id=root["id"])
    parent_b = make_organization(tenant_id=tenant["id"], name="二部", parent_id=root["id"])
    child = make_organization(
        tenant_id=tenant["id"], name="销售", parent_id=parent_a["id"]
    )

    moved = client.patch(
        f"/api/v1/organizations/{child['id']}",
        json={"parent_id": parent_b["id"]},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert moved.status_code == 200, moved.text
    data = moved.json()["data"]
    assert data["id"] == child["id"]
    assert data["parent_id"] == parent_b["id"]
    assert data["name"] == "销售"
    assert data["version"] == 2
    assert moved.headers["etag"] == '"2"'

    # 落库回读：不是只改了响应，父指针确实写进了 organizations 行
    rows, _ = org_svc.list_organizations(tenant["id"], limit=20, cursor=None)
    stored = {row["id"]: row for row in rows}
    assert stored[child["id"]]["parent_id"] == parent_b["id"]
    assert stored[child["id"]]["version"] == 2


def test_move_into_sibling_name_conflict(make_tenant, make_organization):
    """仅换父节点也会换兄弟集合：目标父下已有同名组织 → 兄弟复检 409。"""
    tenant = make_tenant()
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)
    parent_a = make_organization(tenant_id=tenant["id"], name="一部", parent_id=root["id"])
    parent_b = make_organization(tenant_id=tenant["id"], name="二部", parent_id=root["id"])
    a_sales = make_organization(
        tenant_id=tenant["id"], name="销售", parent_id=parent_a["id"]
    )
    make_organization(tenant_id=tenant["id"], name="销售", parent_id=parent_b["id"])

    with pytest.raises(ServiceError) as excinfo:
        org_svc.update_organization(
            tenant["id"],
            a_sales["id"],
            expected_version=1,
            changes={"parent_id": parent_b["id"]},
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "同一父组织下已存在同名组织"


def test_update_kind_only_bumps_version_without_sibling_check(
    make_tenant, make_organization
):
    """只改 kind：不动名字/父节点，不触发同父同名复检，仍走版本 CAS。"""
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="独苗", parent_id=None)

    view = org_svc.update_organization(
        tenant["id"], org["id"], expected_version=1, changes={"kind": "agency"}
    )
    assert view["kind"] == "agency"
    assert view["name"] == "独苗"
    assert view["version"] == 2


def test_update_with_empty_changes_is_read_only(make_tenant, make_organization):
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="名", parent_id=None)

    view = org_svc.update_organization(
        tenant["id"], org["id"], expected_version=1, changes={}
    )
    assert view["version"] == 1


def test_update_rejects_unknown_change_key(make_tenant, make_organization):
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="名", parent_id=None)

    with pytest.raises(ServiceError) as excinfo:
        org_svc.update_organization(
            tenant["id"], org["id"], expected_version=1, changes={"status": "x"}
        )
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("INVALID_REQUEST", 400)


def test_update_missing_org_is_404(make_tenant):
    tenant = make_tenant()
    with pytest.raises(ServiceError) as excinfo:
        org_svc.update_organization(
            tenant["id"], str(uuid.uuid4()), expected_version=1, changes={"name": "x"}
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == (
        "RESOURCE_NOT_FOUND",
        404,
    )


def test_update_cross_tenant_is_404(make_tenant, make_organization):
    """越租户的组织 id 统一 404，不泄露存在性。"""
    mine = make_tenant()
    other = make_tenant()
    foreign = make_organization(tenant_id=other["id"], name="别家", parent_id=None)

    with pytest.raises(ServiceError) as excinfo:
        org_svc.update_organization(
            mine["id"], foreign["id"], expected_version=1, changes={"name": "偷改"}
        )
    assert (_error(excinfo).code, _error(excinfo).status_code) == (
        "RESOURCE_NOT_FOUND",
        404,
    )


# ---- 服务层：停用（被引用拒绝 / 幂等 / 缺失） ----


def test_disable_leaf_org_bumps_version(make_tenant, make_organization):
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="叶子", parent_id=None)

    view = org_svc.disable_organization(tenant["id"], org["id"])
    assert view["enabled"] is False
    assert view["version"] == 2

    again = org_svc.disable_organization(tenant["id"], org["id"])
    assert again["enabled"] is False
    assert again["version"] == 2  # 重复停用幂等，不再叠加版本


def test_disable_org_with_children_is_resource_in_use(make_tenant, make_organization):
    tenant = make_tenant()
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)
    make_organization(tenant_id=tenant["id"], name="子", parent_id=root["id"])

    with pytest.raises(ServiceError) as excinfo:
        org_svc.disable_organization(tenant["id"], root["id"])
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("RESOURCE_IN_USE", 409)
    assert err.message == "组织下仍有子组织，不能停用"


def test_disable_org_with_members_is_resource_in_use(
    make_tenant, make_organization, make_membership
):
    tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="有人", parent_id=None)
    make_membership(tenant_id=tenant["id"], organization_id=org["id"])

    with pytest.raises(ServiceError) as excinfo:
        org_svc.disable_organization(tenant["id"], org["id"])
    err = _error(excinfo)
    assert (err.code, err.status_code) == ("RESOURCE_IN_USE", 409)
    assert err.message == "仍有成员挂靠该组织，不能停用"


def test_disable_missing_org_is_404(make_tenant):
    tenant = make_tenant()
    with pytest.raises(ServiceError) as excinfo:
        org_svc.disable_organization(tenant["id"], str(uuid.uuid4()))
    assert (_error(excinfo).code, _error(excinfo).status_code) == (
        "RESOURCE_NOT_FOUND",
        404,
    )


# ---- 服务层：列表分页与租户隔离 ----


def test_list_paginates_with_cursor(make_tenant, make_organization):
    tenant = make_tenant()
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)
    make_organization(tenant_id=tenant["id"], name="一", parent_id=root["id"])
    make_organization(tenant_id=tenant["id"], name="二", parent_id=root["id"])

    page1, cursor1 = org_svc.list_organizations(tenant["id"], limit=2, cursor=None)
    assert len(page1) == 2
    assert cursor1 == page1[-1]["id"]

    page2, cursor2 = org_svc.list_organizations(tenant["id"], limit=2, cursor=cursor1)
    assert cursor2 is None
    assert len(page2) == 1
    seen = {row["id"] for row in page1} | {row["id"] for row in page2}
    assert len(seen) == 3


def test_list_rejects_malformed_and_unknown_cursor(make_tenant):
    tenant = make_tenant()
    with pytest.raises(ServiceError) as malformed:
        org_svc.list_organizations(tenant["id"], limit=20, cursor="not-a-uuid")
    assert (_error(malformed).code, _error(malformed).status_code) == (
        "INVALID_REQUEST",
        400,
    )

    with pytest.raises(ServiceError) as unknown:
        org_svc.list_organizations(tenant["id"], limit=20, cursor=str(uuid.uuid4()))
    assert (_error(unknown).code, _error(unknown).status_code) == (
        "INVALID_REQUEST",
        400,
    )


def test_list_is_tenant_scoped(make_tenant, make_organization):
    mine = make_tenant()
    other = make_tenant()
    make_organization(tenant_id=mine["id"], name="我的", parent_id=None)
    foreign = make_organization(tenant_id=other["id"], name="别家", parent_id=None)

    rows, _ = org_svc.list_organizations(mine["id"], limit=20, cursor=None)
    assert [row["name"] for row in rows] == ["我的"]
    assert foreign["id"] not in {row["id"] for row in rows}


# ---- 路由：M 会话与 CSRF/Origin ----


def test_routes_require_m_session(client):
    list_resp = client.get("/api/v1/organizations")
    assert list_resp.status_code == 401
    assert list_resp.json()["error"]["code"] == "AUTH_REQUIRED"

    create_resp = client.post(
        "/api/v1/organizations", json={"name": "总部", "kind": "department"}
    )
    assert create_resp.status_code == 401
    assert create_resp.json()["error"]["code"] == "AUTH_REQUIRED"

    org_id = str(uuid.uuid4())
    patch_resp = client.patch(
        f"/api/v1/organizations/{org_id}",
        json={"name": "新名"},
        headers={"If-Match": '"1"'},
    )
    assert patch_resp.status_code == 401
    assert patch_resp.json()["error"]["code"] == "AUTH_REQUIRED"

    disable_resp = client.post(f"/api/v1/organizations/{org_id}/disable")
    assert disable_resp.status_code == 401
    assert disable_resp.json()["error"]["code"] == "AUTH_REQUIRED"


def test_write_requires_origin_and_csrf(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)

    no_origin = client.post("/api/v1/organizations", json={"name": "总部", "kind": "department"})
    assert no_origin.status_code == 403
    assert no_origin.json()["error"]["code"] == "FORBIDDEN"

    no_token = client.post(
        "/api/v1/organizations",
        json={"name": "总部", "kind": "department"},
        headers={"Origin": "http://testserver"},
    )
    assert no_token.status_code == 403
    assert no_token.json()["error"]["code"] == "FORBIDDEN"

    bad_token = client.post(
        "/api/v1/organizations",
        json={"name": "总部", "kind": "department"},
        headers={"Origin": "http://testserver", "X-CSRF-Token": "wrong"},
    )
    assert bad_token.status_code == 403
    assert bad_token.json()["error"]["code"] == "FORBIDDEN"


# ---- 路由：创建 / 列表 / 单根兜底 / 分页参数 ----


def test_create_and_list_flow_scoped_to_tenant(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_organization
):
    tenant, csrf = _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)
    other_tenant = make_tenant()
    make_organization(tenant_id=other_tenant["id"], name="别家租户", parent_id=None)

    created = client.post(
        "/api/v1/organizations",
        json={"name": "总部", "kind": "department"},
        headers=_write_headers(csrf),
    )
    assert created.status_code == 201, created.text
    body = created.json()["data"]
    assert body["name"] == "总部"
    assert body["parent_id"] is None
    assert body["version"] == 1
    assert created.headers["etag"] == '"1"'
    assert created.headers["location"] == f"/api/v1/organizations/{body['id']}"

    listed = client.get("/api/v1/organizations")
    assert listed.status_code == 200
    payload = listed.json()
    assert [row["name"] for row in payload["data"]] == ["总部"]
    assert payload["page"] == {"limit": 20, "next_cursor": None}
    assert payload["trace_id"]

    second_root = client.post(
        "/api/v1/organizations",
        json={"name": "第二个根", "kind": "department"},
        headers=_write_headers(csrf),
    )
    assert second_root.status_code == 409
    assert second_root.json()["error"]["code"] == "STATE_CONFLICT"
    assert second_root.json()["error"]["message"] == "该租户已有根组织"

    bad_cursor = client.get("/api/v1/organizations", params={"cursor": "nope"})
    assert bad_cursor.status_code == 400
    assert bad_cursor.json()["error"]["code"] == "INVALID_REQUEST"

    bad_limit = client.get("/api/v1/organizations", params={"limit": 0})
    assert bad_limit.status_code == 422
    assert bad_limit.json()["error"]["code"] == "VALIDATION_FAILED"

    unknown_field = client.post(
        "/api/v1/organizations",
        json={"name": "总部", "kind": "department", "tenant_id": "x"},
        headers=_write_headers(csrf),
    )
    assert unknown_field.status_code == 422


# ---- 路由：PATCH If-Match CAS 与防环 ----


def test_patch_cas_preconditions_and_cycle(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_organization
):
    tenant, csrf = _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)
    child = make_organization(tenant_id=tenant["id"], name="子", parent_id=root["id"])

    missing = client.patch(
        f"/api/v1/organizations/{child['id']}",
        json={"name": "新名"},
        headers=_write_headers(csrf),
    )
    assert missing.status_code == 428
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    stale = client.patch(
        f"/api/v1/organizations/{child['id']}",
        json={"name": "新名"},
        headers=_write_headers(csrf, **{"If-Match": '"99"'}),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
    assert stale.json()["error"]["details"] == [{"field": "version", "reason": "stale"}]

    malformed = client.patch(
        f"/api/v1/organizations/{child['id']}",
        json={"name": "新名"},
        headers=_write_headers(csrf, **{"If-Match": "version-one"}),
    )
    assert malformed.status_code == 400
    assert malformed.json()["error"]["code"] == "INVALID_REQUEST"

    renamed = client.patch(
        f"/api/v1/organizations/{child['id']}",
        json={"name": "新名"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["data"]["name"] == "新名"
    assert renamed.json()["data"]["version"] == 2
    assert renamed.headers["etag"] == '"2"'

    cycle = client.patch(
        f"/api/v1/organizations/{root['id']}",
        json={"parent_id": child["id"]},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert cycle.status_code == 409
    assert cycle.json()["error"]["code"] == "STATE_CONFLICT"
    assert "自身或其后代" in cycle.json()["error"]["message"]

    null_name = client.patch(
        f"/api/v1/organizations/{child['id']}",
        json={"name": None},
        headers=_write_headers(csrf, **{"If-Match": '"2"'}),
    )
    assert null_name.status_code == 422

    unknown_patch_field = client.patch(
        f"/api/v1/organizations/{child['id']}",
        json={"enabled": False},
        headers=_write_headers(csrf, **{"If-Match": '"2"'}),
    )
    assert unknown_patch_field.status_code == 422


# ---- 路由：停用被引用拒绝 / 成功停用 ----


def test_disable_conflicts_and_success(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_organization, make_membership
):
    tenant, csrf = _seed_login(client, db_engine, make_tenant, make_user, mfa_keyring)
    root = make_organization(tenant_id=tenant["id"], name="根", parent_id=None)
    child = make_organization(tenant_id=tenant["id"], name="子", parent_id=root["id"])
    occupied = make_organization(tenant_id=tenant["id"], name="有人", parent_id=root["id"])
    make_membership(tenant_id=tenant["id"], organization_id=occupied["id"])

    in_use_child = client.post(
        f"/api/v1/organizations/{root['id']}/disable", headers=_write_headers(csrf)
    )
    assert in_use_child.status_code == 409
    assert in_use_child.json()["error"]["code"] == "RESOURCE_IN_USE"

    in_use_member = client.post(
        f"/api/v1/organizations/{occupied['id']}/disable", headers=_write_headers(csrf)
    )
    assert in_use_member.status_code == 409
    assert in_use_member.json()["error"]["code"] == "RESOURCE_IN_USE"

    disabled = client.post(
        f"/api/v1/organizations/{child['id']}/disable", headers=_write_headers(csrf)
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["data"]["enabled"] is False
    assert disabled.json()["data"]["version"] == 2
    assert disabled.headers["etag"] == '"2"'

    again = client.post(
        f"/api/v1/organizations/{child['id']}/disable", headers=_write_headers(csrf)
    )
    assert again.status_code == 200
    assert again.json()["data"]["version"] == 2


# ---- 路由：权限门（organizations.read/create/update，HIGH-1 门补齐） ----


def test_organizations_endpoints_gated_by_permission_codes(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_organization
):
    # 零权限成员（直登）：读/建/改/停四端点都在权限门前 403
    tenant, csrf = _seed_login(
        client, db_engine, make_tenant, make_user, mfa_keyring, codes=()
    )
    org = make_organization(tenant_id=tenant["id"], name="目标组织", parent_id=None)
    listed = client.get("/api/v1/organizations")
    assert listed.status_code == 403, listed.text
    assert listed.json()["error"] == {
        "code": "FORBIDDEN",
        "message": "权限不足",
        "details": None,
    }
    created = client.post(
        "/api/v1/organizations",
        json={"name": "偷建", "kind": "department"},
        headers=_write_headers(csrf),
    )
    assert created.status_code == 403, created.text
    assert created.json()["error"]["message"] == "权限不足"
    patched = client.patch(
        f"/api/v1/organizations/{org['id']}",
        json={"name": "偷改"},
        headers=_write_headers(csrf, **{"If-Match": '"1"'}),
    )
    assert patched.status_code == 403, patched.text
    assert patched.json()["error"]["message"] == "权限不足"
    disabled = client.post(
        f"/api/v1/organizations/{org['id']}/disable", headers=_write_headers(csrf)
    )
    assert disabled.status_code == 403, disabled.text
    assert disabled.json()["error"]["message"] == "权限不足"

    # 只持 organizations.read（非管理码直登）：读 200，三个写端点仍 403
    read_tenant, read_csrf = _seed_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="orgreader",
        codes=("organizations.read",),
    )
    make_organization(tenant_id=read_tenant["id"], name="可读组织", parent_id=None)
    allowed_read = client.get("/api/v1/organizations")
    assert allowed_read.status_code == 200, allowed_read.text
    assert len(allowed_read.json()["data"]) >= 1
    denied_create = client.post(
        "/api/v1/organizations",
        json={"name": "仍偷建", "kind": "department"},
        headers=_write_headers(read_csrf),
    )
    assert denied_create.status_code == 403, denied_create.text
    denied_patch = client.patch(
        f"/api/v1/organizations/{uuid.uuid4()}",
        json={"name": "x"},
        headers=_write_headers(read_csrf, **{"If-Match": '"1"'}),
    )
    assert denied_patch.status_code == 403, denied_patch.text
    denied_disable = client.post(
        f"/api/v1/organizations/{uuid.uuid4()}/disable", headers=_write_headers(read_csrf)
    )
    assert denied_disable.status_code == 403, denied_disable.text
