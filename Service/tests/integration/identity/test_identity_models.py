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


def test_organizations_have_single_root_per_tenant_constraint():
    from sqlalchemy.dialects.mysql import TINYINT

    cols = {c.name: c for c in m.Organization.__table__.columns}
    assert cols["root_key"].computed is not None
    assert cols["root_key"].computed.persisted is True
    assert isinstance(cols["root_key"].type, TINYINT)
    assert cols["root_key"].type.unsigned is True
    assert "uq_organizations_single_root" in _uq_names(m.Organization.__table__)


TENANT_TABLES = (
    "memberships",
    "organizations",
    "tenant_domains",
    "member_invitations",
    "auth_sessions",
    "roles",
    "role_permissions",
    "member_roles",
    "resource_grants",
    "job_runs",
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


def test_mfa_envelope_columns_use_ascii_bin_collation():
    for table_name, column_name in (
        ("users", "mfa_secret_ref"),
        ("auth_challenges", "pending_secret_ref"),
    ):
        column = m.Base.metadata.tables[table_name].c[column_name]
        assert column.type.collation == "ascii_bin"


def test_auth_sessions_membership_fk_mapping():
    # 会话的成员外键必须是复合 (tenant_id, membership_id)：单列引用会让会话跨租户悬挂
    by_name = {fk.name: fk for fk in m.AuthSession.__table__.foreign_key_constraints}
    fk = by_name.get("fk_auth_sessions_membership")
    assert fk is not None
    assert tuple(fk.column_keys) == ("tenant_id", "membership_id")
    assert fk.referred_table.name == "memberships"
    # 被引用列与 memberships 复合主键一一对应，保证会话与租户同源
    assert tuple(e.column.name for e in fk.elements) == ("tenant_id", "id")


def test_invitation_organization_fk_is_tenant_scoped():
    table = m.MemberInvitation.__table__
    fk = next(
        (
            constraint
            for constraint in table.foreign_key_constraints
            if constraint.name == "fk_member_invitations_org"
        ),
        None,
    )

    assert fk is not None
    assert tuple(fk.column_keys) == ("tenant_id", "organization_id")
    assert tuple(element.column.name for element in fk.elements) == ("tenant_id", "id")


def test_invitation_role_ids_use_json_column():
    from sqlalchemy import JSON

    column = m.MemberInvitation.__table__.c.role_ids

    assert isinstance(column.type, JSON)


def test_unsigned_version_and_authentication_counters():
    from sqlalchemy.dialects.mysql import INTEGER as MYSQL_INTEGER

    for table in m.Base.metadata.tables.values():
        for column in table.columns:
            if column.name in {"version", "authz_version", "attempts"}:
                assert isinstance(column.type, MYSQL_INTEGER)
                assert column.type.unsigned is True, f"{table.name}.{column.name} is not unsigned"


def test_migrated_schema_has_identity_tables(db_engine, migrated):
    from sqlalchemy import inspect

    names = set(inspect(db_engine).get_table_names())
    expected = {
        "tenants",
        "users",
        "memberships",
        "organizations",
        "auth_sessions",
        "permissions",
        "menus",
    }
    assert expected <= names


def test_mysql_migration_adds_single_root_guard(db_engine, migrated):
    from sqlalchemy import inspect
    from sqlalchemy.dialects.mysql import TINYINT

    inspector = inspect(db_engine)
    columns = {column["name"]: column for column in inspector.get_columns("organizations")}
    constraints = {
        constraint["name"]
        for constraint in inspector.get_unique_constraints("organizations")
    }

    assert isinstance(columns["root_key"]["type"], TINYINT)
    assert columns["root_key"]["type"].unsigned is True
    assert "uq_organizations_single_root" in constraints


def test_mysql_migration_preserves_mfa_envelope_binary_collation(db_engine, migrated):
    from sqlalchemy import inspect

    inspector = inspect(db_engine)
    users = {column["name"]: column for column in inspector.get_columns("users")}
    challenges = {
        column["name"]: column for column in inspector.get_columns("auth_challenges")
    }

    assert users["mfa_secret_ref"]["type"].collation == "ascii_bin"
    assert challenges["pending_secret_ref"]["type"].collation == "ascii_bin"


def test_mysql_invitation_columns_and_constraints_match_spec(db_engine, migrated):
    from sqlalchemy import inspect

    inspector = inspect(db_engine)
    columns = {column["name"]: column for column in inspector.get_columns("member_invitations")}
    foreign_keys = {fk["name"]: fk for fk in inspector.get_foreign_keys("member_invitations")}

    assert columns["role_ids"]["type"].__class__.__name__.lower() == "json"
    assert "role_ids_json" not in columns
    assert foreign_keys["fk_member_invitations_org"]["constrained_columns"] == [
        "tenant_id",
        "organization_id",
    ]
    assert foreign_keys["fk_member_invitations_org"]["referred_columns"] == ["tenant_id", "id"]


def test_mysql_counter_columns_are_unsigned(db_engine, migrated):
    from sqlalchemy import text

    with db_engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE "
                "FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA=DATABASE() "
                "AND COLUMN_NAME IN ('version','authz_version','attempts')"
            )
        ).all()

    assert rows
    assert all(row.COLUMN_TYPE.endswith("unsigned") for row in rows)


def test_mysql_rejects_invitation_to_other_tenant_organization(
    db_engine, make_tenant, clean_tables
):
    import uuid

    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    tenant_a = make_tenant()
    tenant_b = make_tenant()
    organization_id = str(uuid.uuid4())
    invitation_id = str(uuid.uuid4())
    now = "2026-09-20 00:00:00.000000"

    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO organizations "
                "(tenant_id,id,created_at,updated_at,version,parent_id,name,kind,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,"
                "1,NULL,'Org A','agency',1)"
            ),
            {"tenant": tenant_a["id"], "id": organization_id, "now": now},
        )

    with pytest.raises(IntegrityError):
        with db_engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO member_invitations "
                    "(tenant_id,id,created_at,updated_at,version,email,login_name,organization_id,"
                    "role_ids,token_hash,expires_at) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,"
                    "1,'invite@synth.cn','invite',"
                    "UNHEX(REPLACE(:org,'-','')),JSON_ARRAY(),:token,:expires)"
                ),
                {
                    "tenant": tenant_b["id"],
                    "id": invitation_id,
                    "org": organization_id,
                    "token": uuid.uuid4().hex,
                    "now": now,
                    "expires": "2026-09-21 00:00:00.000000",
                },
            )


def test_mysql_rejects_second_root_even_when_organization_names_differ(
    db_engine, make_tenant, clean_tables
):
    import uuid

    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    tenant = make_tenant()
    now = "2026-09-20 00:00:00.000000"
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO organizations "
                "(tenant_id,id,created_at,updated_at,version,parent_id,name,kind,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,"
                "1,NULL,'Root A','department',1)"
            ),
            {"tenant": tenant["id"], "id": str(uuid.uuid4()), "now": now},
        )

    with pytest.raises(IntegrityError):
        with db_engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(tenant_id,id,created_at,updated_at,version,parent_id,name,kind,enabled) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,"
                    "1,NULL,'Root B','department',1)"
                ),
                {"tenant": tenant["id"], "id": str(uuid.uuid4()), "now": now},
            )


def test_mysql_persists_invitation_role_ids_as_json(db_engine, make_tenant, clean_tables):
    import uuid

    from sqlalchemy import text

    tenant = make_tenant()
    organization_id = str(uuid.uuid4())
    invitation_id = str(uuid.uuid4())
    now = "2026-09-20 00:00:00.000000"
    role_ids = [str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())]

    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO organizations "
                "(tenant_id,id,created_at,updated_at,version,parent_id,name,kind,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,"
                "1,NULL,'Org','agency',1)"
            ),
            {"tenant": tenant["id"], "id": organization_id, "now": now},
        )
        connection.execute(
            text(
                "INSERT INTO member_invitations "
                "(tenant_id,id,created_at,updated_at,version,email,login_name,organization_id,"
                "role_ids,token_hash,expires_at) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "'invite@synth.cn','invite',UNHEX(REPLACE(:org,'-','')),:role_ids,:token,:expires)"
            ),
            {
                "tenant": tenant["id"],
                "id": invitation_id,
                "org": organization_id,
                "role_ids": __import__("json").dumps(role_ids),
                "token": uuid.uuid4().hex,
                "now": now,
                "expires": "2026-09-21 00:00:00.000000",
            },
        )
        saved = connection.execute(
            text(
                "SELECT JSON_UNQUOTE(JSON_EXTRACT(role_ids,'$[0]')),JSON_LENGTH(role_ids) "
                "FROM member_invitations WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": invitation_id},
        ).one()

    assert saved[0] == role_ids[0]
    assert saved[1] == 3


def test_mysql_foreign_key_checks_remain_enabled_for_application_connections(db_engine):
    from sqlalchemy import text

    with db_engine.connect() as connection:
        assert connection.execute(text("SELECT @@FOREIGN_KEY_CHECKS")).scalar_one() == 1


def test_factories_create_rows(make_tenant, make_user):
    t = make_tenant(code="acme-fix")
    u = make_user(email_normalized="fix@x.cn")
    assert t["id"] and u["id"]
