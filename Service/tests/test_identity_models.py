"""身份模型：列规格与 DATA-MODEL-SPEC 一致；复合租户主键生效。"""
from app.modules.identity import models as m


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
