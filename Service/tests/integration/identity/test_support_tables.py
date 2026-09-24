"""rev6 表结构：support_access 三表（O10 可空 grant_id、L6 审批锁语义的载体）。"""

import json
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError, OperationalError


def test_support_tables_shapes(db_engine, migrated):
    inspector = inspect(db_engine)
    req_cols = {c["name"]: c for c in inspector.get_columns("support_access_requests")}
    assert set(req_cols) == {
        "id",
        "tenant_id",
        "created_at",
        "updated_at",
        "version",
        "support_user_id",
        "requested_actions",
        "requested_resource_scope",
        "reason",
        "expires_at",
        "decision",
        "decided_by",
        "grant_id",
    }
    grant_cols = {c["name"]: c for c in inspector.get_columns("support_access_grants")}
    assert set(grant_cols) == {
        "id",
        "tenant_id",
        "created_at",
        "updated_at",
        "version",
        "support_user_id",
        "approved_by",
        "reason",
        "allowed_actions",
        "resource_scope",
        "expires_at",
        "revoked_at",
    }
    sess_cols = {c["name"]: c for c in inspector.get_columns("support_sessions")}
    assert set(sess_cols) == {
        "id",
        "tenant_id",
        "created_at",
        "updated_at",
        "version",
        "grant_id",
        "platform_session_id",
        "token_hash",
        "status",
        "expires_at",
    }
    # 文本宽度锁死：装不下业务满额值的列宽等同于列缺失（reason 500、decision 10、token 64）
    assert req_cols["reason"]["type"].length == 500
    assert req_cols["decision"]["type"].length == 10
    assert grant_cols["reason"]["type"].length == 500
    assert sess_cols["token_hash"]["type"].length == 64
    assert sess_cols["token_hash"]["type"].collation == "ascii_bin"

    # 复合主键列序（D07）：翻转会破坏 (tenant_id, grant_id) 复合外键的最左前缀
    for name in ("support_access_requests", "support_access_grants", "support_sessions"):
        pk = inspector.get_pk_constraint(name)["constrained_columns"]
        assert pk == ["tenant_id", "id"], f"{name}: {pk}"

    # O10：grant_id 未批准前 NULL（多 NULL 合法）、批准后指向 grants——可空复合 FK；
    # 被引键必须唯一，grants PK=(tenant_id,id)，单列引用 id 会被 MySQL 6125 拒绝建表
    req_fks = {fk["name"]: fk for fk in inspector.get_foreign_keys("support_access_requests")}
    grant_fk = req_fks["fk_support_access_requests_grant"]
    assert grant_fk["constrained_columns"] == ["tenant_id", "grant_id"]
    assert grant_fk["referred_columns"] == ["tenant_id", "id"]
    assert grant_fk["referred_table"] == "support_access_grants"
    # DMS 三表列注"support_user_id FK"：被支持的平台成员，单列指向平台成员主键
    user_fk = req_fks["fk_support_access_requests_support_user"]
    assert user_fk["constrained_columns"] == ["support_user_id"]
    assert user_fk["referred_table"] == "platform_memberships"
    grant_fks = {fk["name"]: fk for fk in inspector.get_foreign_keys("support_access_grants")}
    assert (
        grant_fks["fk_support_access_grants_support_user"]["referred_table"]
        == "platform_memberships"
    )
    # S 会话双重绑定的库层载体：grant 复合 FK + 平台会话单列 FK（G 表 PK 单列可引）
    sess_fks = {fk["name"]: fk for fk in inspector.get_foreign_keys("support_sessions")}
    assert sess_fks["fk_support_sessions_grant"]["constrained_columns"] == [
        "tenant_id",
        "grant_id",
    ]
    assert sess_fks["fk_support_sessions_platform"]["referred_table"] == "platform_sessions"
    # 三表挂靠租户主体：与既有 T 表同惯例的单列租户外键
    assert req_fks["fk_support_access_requests_tenant"]["constrained_columns"] == ["tenant_id"]
    assert req_fks["fk_support_access_requests_tenant"]["referred_table"] == "tenants"
    assert grant_fks["fk_support_access_grants_tenant"]["constrained_columns"] == ["tenant_id"]
    assert grant_fks["fk_support_access_grants_tenant"]["referred_table"] == "tenants"
    assert sess_fks["fk_support_sessions_tenant"]["constrained_columns"] == ["tenant_id"]
    assert sess_fks["fk_support_sessions_tenant"]["referred_table"] == "tenants"
    # 批准人/决定人是本租户 M 成员：复合 (tenant_id, x) 指向 memberships 复合主键
    approved_fk = grant_fks["fk_support_access_grants_approved_by"]
    assert approved_fk["constrained_columns"] == ["tenant_id", "approved_by"]
    assert approved_fk["referred_columns"] == ["tenant_id", "id"]
    assert approved_fk["referred_table"] == "memberships"
    decided_fk = req_fks["fk_support_access_requests_decided_by"]
    assert decided_fk["constrained_columns"] == ["tenant_id", "decided_by"]
    assert decided_fk["referred_columns"] == ["tenant_id", "id"]
    assert decided_fk["referred_table"] == "memberships"
    sess_uqs = {c["name"] for c in inspector.get_unique_constraints("support_sessions")}
    assert "uq_support_sessions_token" in sess_uqs
    req_checks = {
        c["name"] for c in inspector.get_check_constraints("support_access_requests")
    }
    assert "chk_support_access_requests_decision" in req_checks
    sess_checks = {c["name"] for c in inspector.get_check_constraints("support_sessions")}
    assert "chk_support_sessions_status" in sess_checks


def test_support_rows_actually_insert(
    make_tenant,
    make_platform_membership,
    make_support_request,
    make_support_grant,
    clean_tables,
    db_engine,
):
    # P3 真雷教训：形状断言全绿也可能整列装不下值——长值必须真实 INSERT 并回读比对
    tenant = make_tenant()
    member = make_platform_membership()
    reason_500 = "因" * 500  # String(500) 满额：多字节按字符计数，列宽缩水即插不进
    long_actions = [f"action.{i:03d}" for i in range(100)]
    long_scope = [f"tenant/{tenant['id']}/res/{i:04d}" for i in range(200)]

    request = make_support_request(
        tenant_id=tenant["id"],
        support_user_id=member["id"],
        requested_actions=long_actions,
        requested_resource_scope=long_scope,
        reason=reason_500,
    )
    grant = make_support_grant(
        tenant_id=tenant["id"],
        support_user_id=member["id"],
        allowed_actions=long_actions,
        resource_scope=long_scope,
        reason=reason_500,
    )

    with db_engine.connect() as conn:
        req_row = conn.execute(
            text(
                "SELECT requested_actions, requested_resource_scope, reason, decision"
                " FROM support_access_requests"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"t": tenant["id"], "i": request["id"]},
        ).one()
        grant_row = conn.execute(
            text(
                "SELECT allowed_actions, resource_scope, reason, revoked_at"
                " FROM support_access_grants"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"t": tenant["id"], "i": grant["id"]},
        ).one()
    assert req_row.decision == "pending"
    assert len(req_row.reason) == 500
    assert json.loads(req_row.requested_actions) == long_actions
    assert json.loads(req_row.requested_resource_scope) == long_scope
    assert grant_row.revoked_at is None
    assert len(grant_row.reason) == 500
    assert json.loads(grant_row.allowed_actions) == long_actions
    assert json.loads(grant_row.resource_scope) == long_scope

    # S 会话：token 64 位混合大小写原样回读——ascii_bin 不折叠大小写（D04）
    platform_session_id = str(uuid.uuid4())
    token = (uuid.uuid4().hex + uuid.uuid4().hex)[:64]
    token = token[:32].upper() + token[32:]
    now = request["created_at"]
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO platform_sessions (id, created_at, updated_at, version,"
                " platform_membership_id, token_hash, status, expires_at, last_seen_at,"
                " authz_version)"
                " VALUES (UNHEX(REPLACE(:id,'-','')), :now, :now, 1,"
                " UNHEX(REPLACE(:m,'-','')), :token, 'active', :now, :now, 1)"
            ),
            {
                "id": platform_session_id,
                "m": member["id"],
                "token": uuid.uuid4().hex,
                "now": now,
            },
        )
        support_session_id = str(uuid.uuid4())
        conn.execute(
            text(
                "INSERT INTO support_sessions (tenant_id, id, created_at, updated_at, version,"
                " grant_id, platform_session_id, token_hash, status, expires_at)"
                " VALUES (UNHEX(REPLACE(:t,'-','')), UNHEX(REPLACE(:i,'-','')), :now, :now, 1,"
                " UNHEX(REPLACE(:g,'-','')), UNHEX(REPLACE(:p,'-','')), :token, 'revoked', :now)"
            ),
            {
                "t": tenant["id"],
                "i": support_session_id,
                "g": grant["id"],
                "p": platform_session_id,
                "token": token,
                "now": now,
            },
        )
        saved = conn.execute(
            text(
                "SELECT token_hash, status FROM support_sessions"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"t": tenant["id"], "i": support_session_id},
        ).one()
    assert saved.token_hash == token
    assert saved.status == "revoked"


def test_support_request_enforces_decision_check_and_user_fk(make_support_request):
    # D05 varchar 枚举 CHECK 真生效：白名单外 decision 被库层拒绝（MySQL 3819）
    with pytest.raises(OperationalError, match="3819"):
        make_support_request(decision="unknown")
    # support_user_id 是真外键：悬空平台成员引用必须被库层拒绝（MySQL 1452）
    with pytest.raises(IntegrityError, match="1452"):
        make_support_request(support_user_id=str(uuid.uuid4()))


def test_support_approver_composite_fk_enforced(
    make_tenant, make_membership, make_support_request, make_support_grant
):
    # 批准人/决定人复合外键：合法同租户引用可插，幽灵 id 与跨租户成员都被库层 1452 拒绝
    tenant = make_tenant()
    approver = make_membership(tenant_id=tenant["id"])
    ghost = str(uuid.uuid4())

    with pytest.raises(IntegrityError, match="1452"):
        make_support_grant(tenant_id=tenant["id"], approved_by=ghost)
    other_member = make_membership()  # 未给 tenant_id：自建另一租户的成员
    with pytest.raises(IntegrityError, match="1452"):
        make_support_grant(tenant_id=tenant["id"], approved_by=other_member["id"])
    grant = make_support_grant(tenant_id=tenant["id"], approved_by=approver["id"])
    assert grant["approved_by"] == approver["id"]

    # decided_by 可空：NULL 天然合法（主冒烟用例已覆盖），非空时必须指向同租户成员
    request = make_support_request(
        tenant_id=tenant["id"], decision="approved", decided_by=approver["id"]
    )
    assert request["decided_by"] == approver["id"]
    with pytest.raises(IntegrityError, match="1452"):
        make_support_request(
            tenant_id=tenant["id"], decision="rejected", decided_by=ghost
        )
    with pytest.raises(IntegrityError, match="1452"):
        make_support_request(
            tenant_id=tenant["id"],
            decision="rejected",
            decided_by=other_member["id"],
        )


def test_support_requests_grant_fk_rejects_dangling_and_cross_tenant(
    make_tenant, make_support_request, make_support_grant
):
    # O10 复合 FK 核心语义：grant_id 只能指向本租户真实 grant——
    # 幽灵 grant_id 与跨租户 grant 都被库层 1452 拒绝，同租户真实引用可插
    tenant = make_tenant()
    with pytest.raises(IntegrityError, match="1452"):
        make_support_request(tenant_id=tenant["id"], grant_id=str(uuid.uuid4()))

    other_tenant = make_tenant()
    grant_other = make_support_grant(tenant_id=other_tenant["id"])
    with pytest.raises(IntegrityError, match="1452"):
        make_support_request(tenant_id=tenant["id"], grant_id=grant_other["id"])

    # 正例对照：同租户 grant 引用合法落库——保证上面的拒绝不是"FK 缺失"的假绿
    grant_same = make_support_grant(tenant_id=tenant["id"])
    linked = make_support_request(tenant_id=tenant["id"], grant_id=grant_same["id"])
    assert linked["grant_id"] == grant_same["id"]


def test_support_tenant_and_session_fks_reject_ghost_references(
    make_tenant,
    make_membership,
    make_platform_membership,
    make_support_request,
    make_support_grant,
    db_engine,
):
    # fk_*_tenant：三表行必须挂靠真实租户——幽灵租户引用都被库层 1452 拒绝。
    # requests 的 decided_by/grant_id 均 NULL，此例单独锁死租户外键；
    # grants 幽灵租户下租户 FK 与 approved_by 复合 FK 同时拒绝（结构存在性由形状断言锁死）
    ghost_tenant = str(uuid.uuid4())
    tenant = make_tenant()
    approver = make_membership(tenant_id=tenant["id"])
    with pytest.raises(IntegrityError, match="1452"):
        make_support_request(tenant_id=ghost_tenant)
    with pytest.raises(IntegrityError, match="1452"):
        make_support_grant(tenant_id=ghost_tenant, approved_by=approver["id"])

    # sessions 侧幽灵引用：grant 复合 FK 与 platform 单列 FK 各自独立拒绝（1452）
    member = make_platform_membership()
    grant = make_support_grant(tenant_id=tenant["id"])
    now = datetime.now(UTC).replace(tzinfo=None)
    platform_session_id = str(uuid.uuid4())
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO platform_sessions (id, created_at, updated_at, version,"
                " platform_membership_id, token_hash, status, expires_at, last_seen_at,"
                " authz_version)"
                " VALUES (UNHEX(REPLACE(:id,'-','')), :now, :now, 1,"
                " UNHEX(REPLACE(:m,'-','')), :token, 'active', :now, :now, 1)"
            ),
            {
                "id": platform_session_id,
                "m": member["id"],
                "token": uuid.uuid4().hex,
                "now": now,
            },
        )

    def _insert_session(tenant_id, grant_id, ref_session_id, token):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO support_sessions (tenant_id, id, created_at, updated_at,"
                    " version, grant_id, platform_session_id, token_hash, status, expires_at)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')), UNHEX(REPLACE(:i,'-','')), :now, :now, 1,"
                    " UNHEX(REPLACE(:g,'-','')), UNHEX(REPLACE(:p,'-','')), :token,"
                    " 'active', :now)"
                ),
                {
                    "t": tenant_id,
                    "i": str(uuid.uuid4()),
                    "g": grant_id,
                    "p": ref_session_id,
                    "token": token,
                    "now": now,
                },
            )

    with pytest.raises(IntegrityError, match="1452"):
        _insert_session(ghost_tenant, grant["id"], platform_session_id, uuid.uuid4().hex)
    with pytest.raises(IntegrityError, match="1452"):
        _insert_session(tenant["id"], str(uuid.uuid4()), platform_session_id, uuid.uuid4().hex)
    with pytest.raises(IntegrityError, match="1452"):
        _insert_session(tenant["id"], grant["id"], str(uuid.uuid4()), uuid.uuid4().hex)
