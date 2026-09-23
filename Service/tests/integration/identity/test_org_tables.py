"""rev5 表结构：resource_grants 多态无 FK（O9）、job_runs 作业行（SM12/L5）。"""

import pytest
from sqlalchemy import inspect, text


def test_resource_grants_and_job_runs_shapes(db_engine, migrated):
    cols = {c["name"] for c in inspect(db_engine).get_columns("resource_grants")}
    assert cols == {
        "id",
        "tenant_id",
        "created_at",
        "updated_at",
        "version",
        "subject_type",
        "subject_id",
        "resource_type",
        "resource_id",
        "actions",
        "expires_at",
    }
    # O9：subject 多态引用不建 FK——服务层强制同租户校验
    assert not [
        fk
        for fk in inspect(db_engine).get_foreign_keys("resource_grants")
        if "subject_id" in fk["constrained_columns"]
    ]
    jcols = {c["name"] for c in inspect(db_engine).get_columns("job_runs")}
    assert {
        "kind",
        "resource_type",
        "resource_id",
        "initiator_type",
        "initiator_id",
        "status",
        "processed",
        "succeeded",
        "failed",
        "attempt",
        "lease_until",
        "lease_generation",
        "next_retry_at",
        "error_code",
        "expected_resource_version",
        "result_resource_type",
        "result_resource_id",
    } <= jcols


def test_org_and_membership_factories_insert_rows(
    make_tenant, make_user, make_organization, make_membership, db_engine
):
    # 工厂冒烟：列名与 models.py 逐列对齐，生成列（parent_key/root_key）不进 INSERT
    tenant = make_tenant()
    user = make_user()
    org = make_organization(tenant_id=tenant["id"], name="工厂组织")
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        organization_id=org["id"],
        login_name="factory-login",
        display_name="工厂成员",
    )
    with db_engine.connect() as conn:
        org_row = conn.execute(
            text(
                "SELECT name, kind FROM organizations"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"t": tenant["id"], "i": org["id"]},
        ).one()
        assert (org_row.name, org_row.kind) == ("工厂组织", "department")
        member_row = conn.execute(
            text(
                "SELECT status, authz_version, login_name FROM memberships"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:i,'-',''))"
            ),
            {"t": tenant["id"], "i": member["id"]},
        ).one()
        assert (member_row.status, member_row.authz_version) == ("invited", 1)
        assert member_row.login_name == "factory-login"
    # 未知列守卫与既有工厂同口径：拼错列名必须当场 TypeError
    with pytest.raises(TypeError, match="未知列"):
        make_organization(nmae="x")
    with pytest.raises(TypeError, match="未知列"):
        make_membership(nmae="x")
