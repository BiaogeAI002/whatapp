"""rev5 表结构：resource_grants 多态无 FK（O9）、job_runs 作业行（SM12/L5）。"""

import json
import uuid
from datetime import UTC, datetime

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
    # O9：subject/resource 多态引用均不建 FK——服务层强制同租户校验（tenant_id 租户 FK 不在此列）
    resource_fks = inspect(db_engine).get_foreign_keys("resource_grants")
    assert not [
        fk for fk in resource_fks if "subject_id" in fk["constrained_columns"]
    ]
    assert not [
        fk for fk in resource_fks if "resource_id" in fk["constrained_columns"]
    ]
    jcols = {c["name"] for c in inspect(db_engine).get_columns("job_runs")}
    assert jcols == {
        "id",
        "tenant_id",
        "created_at",
        "updated_at",
        "version",
        "kind",
        "resource_type",
        "resource_id",
        "initiator_type",
        "initiator_id",
        "expected_resource_version",
        "result_resource_type",
        "result_resource_id",
        "processed",
        "succeeded",
        "failed",
        "status",
        "attempt",
        "lease_until",
        "lease_generation",
        "next_retry_at",
        "error_code",
        "retry_of_job_id",
        "cancel_requested_at",
        "cancel_requested_by",
    }


def test_resource_grants_accepts_organization_subject(db_engine, make_tenant):
    # 回归：'organization' 长 12 字符——列宽若低于 12，CHECK 白名单值会 Data too long 插不进
    tenant = make_tenant()
    now = datetime.now(UTC).replace(tzinfo=None)
    grant_id = str(uuid.uuid4())
    subject_id = str(uuid.uuid4())
    resource_id = str(uuid.uuid4())
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO resource_grants (tenant_id, id, created_at, updated_at, version,"
                " subject_type, subject_id, resource_type, resource_id, actions)"
                " VALUES (UNHEX(REPLACE(:tenant_id,'-','')), UNHEX(REPLACE(:id,'-','')),"
                " :created_at, :updated_at, 1, 'organization',"
                " UNHEX(REPLACE(:subject_id,'-','')), 'role',"
                " UNHEX(REPLACE(:resource_id,'-','')), :actions)"
            ),
            {
                "tenant_id": tenant["id"],
                "id": grant_id,
                "created_at": now,
                "updated_at": now,
                "subject_id": subject_id,
                "resource_id": resource_id,
                "actions": json.dumps(["read"]),
            },
        )
        stored = conn.execute(
            text(
                "SELECT subject_type FROM resource_grants"
                " WHERE tenant_id=UNHEX(REPLACE(:tenant_id,'-',''))"
                " AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant_id": tenant["id"], "id": grant_id},
        ).scalar_one()
    assert stored == "organization"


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
