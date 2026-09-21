"""身份模型：列规格与 DATA-MODEL-SPEC 一致；复合租户主键生效。"""

import os

import pytest

from app.modules.identity import models as m

# CI 常规测试步骤刻意不注入 DATABASE_URL：缺真实库时整组跳过而非失败（与 test_db_infra 同款语义）
pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="需要真实 MySQL（本地 make up；CI 注入步骤随 T02-P1 Task 9 落地）",
)


def _uq_names(table):
    """收集表上以 uq_ 前缀显式命名的唯一约束。

    PK 等自动生成的约束 name 为 None（getattr 默认值不兜底 None），必须先滤掉。
    """
    return {
        name
        for name in (getattr(c, "name", None) for c in table.constraints)
        if name and name.startswith("uq_")
    }


def test_tenants_pk_uq():
    assert m.Tenant.__table__.primary_key.columns.keys() == ["id"]
    assert "uq_tenants_code" in _uq_names(m.Tenant.__table__)


def test_memberships_composite_tenant_pk():
    cols = m.Membership.__table__.primary_key.columns.keys()
    assert cols == ["tenant_id", "id"]
    assert {
        "uq_memberships_tenant_user",
        "uq_memberships_tenant_login",
    } <= _uq_names(m.Membership.__table__)


def test_auth_sessions_access_mode_check():
    checks = [
        c
        for c in m.AuthSession.__table__.constraints
        if getattr(c, "name", "") == "chk_auth_sessions_access_mode"
    ]
    assert len(checks) == 1


def test_organizations_root_generated_column():
    cols = {c.name: c for c in m.Organization.__table__.columns}
    assert "parent_key" in cols
    # STORED 生成列（O2 闭环）：SQLAlchemy 2.x 里 Computed 定义挂在 Column.computed
    assert cols["parent_key"].computed is not None
    assert cols["parent_key"].computed.persisted is True


TENANT_TABLES = (
    "memberships",
    "organizations",
    "tenant_domains",
    "member_invitations",
    "auth_sessions",
    "roles",
    "role_permissions",
    "member_roles",
)


def test_all_tenant_tables_composite_pk_order():
    # 混合基类顺序决定主键列序（D07）：翻转会静默破坏复合 FK 的最左前缀
    for name in TENANT_TABLES:
        cols = m.Base.metadata.tables[name].primary_key.columns.keys()
        assert list(cols) == ["tenant_id", "id"], f"{name}: {cols}"


def test_hash_columns_use_ascii_bin_collation():
    # token 哈希列必须大小写敏感比较（D04）：排序规则漂移会让不同大小写的哈希被判等
    for table in m.Base.metadata.tables.values():
        for col in table.columns:
            if col.name.endswith("_hash"):
                assert getattr(col.type, "collation", None) == "ascii_bin", (
                    f"{table.name}.{col.name} collation={getattr(col.type, 'collation', None)}"
                )


def test_auth_sessions_membership_fk_mapping():
    # 会话的成员外键必须是复合 (tenant_id, membership_id)：单列引用会让会话跨租户悬挂
    by_name = {fk.name: fk for fk in m.AuthSession.__table__.foreign_key_constraints}
    fk = by_name.get("fk_auth_sessions_membership")
    assert fk is not None
    assert tuple(fk.column_keys) == ("tenant_id", "membership_id")
    assert fk.referred_table.name == "memberships"
    # 被引用列与 memberships 复合主键一一对应，保证会话与租户同源
    assert tuple(e.column.name for e in fk.elements) == ("tenant_id", "id")


def test_migrated_schema_has_identity_tables(db_engine, migrated):
    from sqlalchemy import inspect

    names = set(inspect(db_engine).get_table_names())
    expected = {
        "tenants", "users", "memberships", "organizations", "auth_sessions", "permissions", "menus",
    }
    assert expected <= names


def test_factories_create_rows(make_tenant, make_user):
    t = make_tenant(code="acme-fix")
    u = make_user(email="fix@x.cn")
    assert t["id"] and u["id"]
