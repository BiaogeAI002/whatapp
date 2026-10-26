"""REV-014 tenant permission bootstrap acceptance on real MySQL."""

import json
import uuid

import pytest
from sqlalchemy import text

from app.modules.identity.services.common import ServiceError
from app.modules.identity.services.tenant_permission_bootstrap import (
    bootstrap_role_permissions,
)


def _seed_role(db_engine, tenant_id: str, member_id: str) -> str:
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles "
                "(tenant_id,id,created_at,updated_at,version,name,enabled) VALUES "
                "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:role,'-','')),"
                "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'T06 operators',1)"
            ),
            {"tenant": tenant_id, "role": role_id},
        )
        connection.execute(
            text(
                "INSERT INTO member_roles "
                "(tenant_id,id,created_at,updated_at,version,membership_id,role_id) VALUES "
                "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
                "UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:role,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": str(uuid.uuid4()),
                "member": member_id,
                "role": role_id,
            },
        )
        for code in ("quick_replies.read", "quick_replies.write"):
            connection.execute(
                text(
                    "INSERT INTO permissions "
                    "(id,created_at,updated_at,version,code,description) VALUES "
                    "(UNHEX(REPLACE(:id,'-','')),UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,:code,:code)"
                ),
                {"id": str(uuid.uuid4()), "code": code},
            )
    return role_id


def test_bootstrap_adds_permissions_audits_and_invalidates_bound_members(
    db_engine, make_tenant, make_membership
):
    tenant = make_tenant(code=f"bootstrap-{uuid.uuid4().hex[:8]}")
    member = make_membership(tenant_id=tenant["id"], status="active")
    role_id = _seed_role(db_engine, tenant["id"], member["id"])

    result = bootstrap_role_permissions(
        tenant["code"],
        "T06 operators",
        ["quick_replies.read", "quick_replies.write"],
    )

    assert result == {
        "tenant_code": tenant["code"],
        "role_id": role_id,
        "role_name": "T06 operators",
        "requested_permissions": ["quick_replies.read", "quick_replies.write"],
        "added_permissions": ["quick_replies.read", "quick_replies.write"],
        "invalidated_members": 1,
    }
    with db_engine.connect() as connection:
        codes = connection.execute(
            text(
                "SELECT permission_code FROM role_permissions "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND role_id=UNHEX(REPLACE(:role,'-','')) ORDER BY permission_code"
            ),
            {"tenant": tenant["id"], "role": role_id},
        ).scalars().all()
        authz_version = connection.execute(
            text(
                "SELECT authz_version FROM memberships "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:member,'-',''))"
            ),
            {"tenant": tenant["id"], "member": member["id"]},
        ).scalar_one()
        audit = connection.execute(
            text(
                "SELECT actor_type,action,resource_type,redacted_metadata "
                "FROM platform_audit_logs WHERE target_tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant["id"]},
        ).mappings().one()
    assert codes == ["quick_replies.read", "quick_replies.write"]
    assert authz_version == 2
    assert audit["actor_type"] == "system"
    assert audit["action"] == "tenant.role_permissions.bootstrap"
    assert audit["resource_type"] == "role"
    metadata = audit["redacted_metadata"]
    if isinstance(metadata, str):
        metadata = json.loads(metadata)
    assert metadata["added_permissions"] == codes


def test_bootstrap_replay_does_not_reinvalidate_member(
    db_engine, make_tenant, make_membership
):
    tenant = make_tenant(code=f"bootstrap-{uuid.uuid4().hex[:8]}")
    member = make_membership(tenant_id=tenant["id"], status="active")
    _seed_role(db_engine, tenant["id"], member["id"])
    requested = ["quick_replies.read"]

    first = bootstrap_role_permissions(tenant["code"], "T06 operators", requested)
    replay = bootstrap_role_permissions(tenant["code"], "T06 operators", requested)

    assert first["added_permissions"] == requested
    assert replay["added_permissions"] == []
    assert replay["invalidated_members"] == 0
    with db_engine.connect() as connection:
        version = connection.execute(
            text(
                "SELECT authz_version FROM memberships "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:member,'-',''))"
            ),
            {"tenant": tenant["id"], "member": member["id"]},
        ).scalar_one()
    assert version == 2


@pytest.mark.parametrize(
    ("tenant_code", "role_name", "permissions"),
    [
        ("missing-tenant", "T06 operators", ["quick_replies.read"]),
        (None, "missing-role", ["quick_replies.read"]),
        (None, "T06 operators", ["missing.permission"]),
    ],
)
def test_bootstrap_rejects_unknown_targets_without_partial_grants(
    db_engine, make_tenant, make_membership, tenant_code, role_name, permissions
):
    tenant = make_tenant(code=f"bootstrap-{uuid.uuid4().hex[:8]}")
    member = make_membership(tenant_id=tenant["id"], status="active")
    role_id = _seed_role(db_engine, tenant["id"], member["id"])

    with pytest.raises(ServiceError):
        bootstrap_role_permissions(tenant_code or tenant["code"], role_name, permissions)

    with db_engine.connect() as connection:
        count = connection.execute(
            text(
                "SELECT COUNT(*) FROM role_permissions "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND role_id=UNHEX(REPLACE(:role,'-',''))"
            ),
            {"tenant": tenant["id"], "role": role_id},
        ).scalar_one()
    assert count == 0
