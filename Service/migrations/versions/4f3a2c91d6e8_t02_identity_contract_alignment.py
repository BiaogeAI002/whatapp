"""Align invitation integrity and unsigned identity counters with DOC03.

Revision ID: 4f3a2c91d6e8
Revises: 8aac98ab750a
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "4f3a2c91d6e8"
down_revision: Union[str, None] = "8aac98ab750a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    counter_columns = (
        ("tenants", "version"),
        ("users", "version"),
        ("platform_memberships", "version"),
        ("platform_memberships", "authz_version"),
        ("platform_roles", "version"),
        ("platform_role_permissions", "version"),
        ("platform_member_roles", "version"),
        ("platform_sessions", "version"),
        ("platform_sessions", "authz_version"),
        ("auth_challenges", "version"),
        ("auth_challenges", "attempts"),
        ("password_reset_tokens", "version"),
        ("permissions", "version"),
        ("menus", "version"),
        ("organizations", "version"),
        ("memberships", "version"),
        ("memberships", "authz_version"),
        ("tenant_domains", "version"),
        ("member_invitations", "version"),
        ("roles", "version"),
        ("role_permissions", "version"),
        ("member_roles", "version"),
        ("auth_sessions", "version"),
        ("auth_sessions", "authz_version"),
    )
    negative_counts = []
    for table, column in counter_columns:
        count = bind.execute(
            sa.text(f"SELECT COUNT(*) FROM `{table}` WHERE `{column}` < 0")
        ).scalar_one()
        if count:
            negative_counts.append(f"{table}.{column}={count}")
    if negative_counts:
        raise RuntimeError(
            "T02 identity contract migration stopped: negative counters cannot be "
            f"converted to unsigned: {', '.join(negative_counts)}"
        )

    invalid_json = bind.execute(
        sa.text(
            "SELECT COUNT(*) FROM member_invitations "
            "WHERE role_ids_json IS NULL OR JSON_VALID(role_ids_json)=0 "
            "OR JSON_TYPE(CASE WHEN JSON_VALID(role_ids_json) "
            "THEN CAST(role_ids_json AS JSON) ELSE JSON_ARRAY() END) <> 'ARRAY'"
        )
    ).scalar_one()
    invalid_organizations = bind.execute(
        sa.text(
            "SELECT COUNT(*) FROM member_invitations i "
            "LEFT JOIN organizations o ON o.tenant_id=i.tenant_id "
            "AND o.id=i.organization_id "
            "WHERE i.organization_id IS NOT NULL AND o.id IS NULL"
        )
    ).scalar_one()
    duplicate_roots = bind.execute(
        sa.text(
            "SELECT COUNT(*) FROM ("
            "SELECT tenant_id FROM organizations WHERE parent_id IS NULL "
            "GROUP BY tenant_id HAVING COUNT(*) > 1"
            ") roots_with_duplicates"
        )
    ).scalar_one()
    plaintext_mfa = bind.execute(
        sa.text(
            "SELECT (SELECT COUNT(*) FROM users "
            "WHERE mfa_secret_ref IS NOT NULL "
            "AND BINARY mfa_secret_ref NOT LIKE BINARY 'enc:v1:%') "
            "+ (SELECT COUNT(*) FROM auth_challenges "
            "WHERE pending_secret_ref IS NOT NULL "
            "AND BINARY pending_secret_ref NOT LIKE BINARY 'enc:v1:%')"
        )
    ).scalar_one()
    if invalid_json or invalid_organizations or duplicate_roots or plaintext_mfa:
        raise RuntimeError(
            "T02 identity contract migration stopped: "
            f"invalid role_ids arrays={invalid_json}, "
            f"cross-tenant or missing organizations={invalid_organizations}, "
            f"tenants with multiple root organizations={duplicate_roots}, "
            f"legacy plaintext MFA values={plaintext_mfa}"
        )

    # All data checks complete before the first MySQL DDL (which implicitly commits).
    for table, column in (
        ("users", "mfa_secret_ref"),
        ("auth_challenges", "pending_secret_ref"),
    ):
        op.alter_column(
            table,
            column,
            existing_type=sa.String(length=255),
            type_=mysql.VARCHAR(255, collation="ascii_bin"),
            existing_nullable=True,
        )

    op.add_column(
        "organizations",
        sa.Column(
            "root_key",
            mysql.TINYINT(unsigned=True),
            sa.Computed("IF(parent_id IS NULL, 1, NULL)", persisted=True),
            nullable=True,
        ),
    )
    op.create_unique_constraint(
        "uq_organizations_single_root",
        "organizations",
        ["tenant_id", "root_key"],
    )

    for table in (
        "tenants",
        "users",
        "platform_memberships",
        "platform_roles",
        "platform_role_permissions",
        "platform_member_roles",
        "platform_sessions",
        "auth_challenges",
        "password_reset_tokens",
        "permissions",
        "menus",
        "organizations",
        "memberships",
        "tenant_domains",
        "member_invitations",
        "roles",
        "role_permissions",
        "member_roles",
        "auth_sessions",
    ):
        op.alter_column(
            table,
            "version",
            existing_type=sa.Integer(),
            type_=mysql.INTEGER(unsigned=True),
            existing_nullable=False,
        )

    for table in ("platform_memberships", "platform_sessions", "memberships", "auth_sessions"):
        op.alter_column(
            table,
            "authz_version",
            existing_type=sa.Integer(),
            type_=mysql.INTEGER(unsigned=True),
            existing_nullable=False,
        )

    op.alter_column(
        "auth_challenges",
        "attempts",
        existing_type=sa.Integer(),
        type_=mysql.INTEGER(unsigned=True),
        existing_nullable=False,
    )

    op.alter_column(
        "member_invitations",
        "role_ids_json",
        new_column_name="role_ids_legacy",
        existing_type=sa.String(length=200),
        existing_nullable=False,
    )
    op.add_column(
        "member_invitations",
        sa.Column("role_ids", mysql.JSON(), nullable=True),
    )
    op.execute(
        "UPDATE member_invitations SET role_ids=CAST(role_ids_legacy AS JSON)"
    )
    op.alter_column(
        "member_invitations",
        "role_ids",
        existing_type=mysql.JSON(),
        nullable=False,
    )
    op.drop_column("member_invitations", "role_ids_legacy")
    op.create_foreign_key(
        "fk_member_invitations_org",
        "member_invitations",
        "organizations",
        ["tenant_id", "organization_id"],
        ["tenant_id", "id"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    too_long = bind.execute(
        sa.text(
            "SELECT COUNT(*) FROM member_invitations "
            "WHERE CHAR_LENGTH(CAST(role_ids AS CHAR)) > 200"
        )
    ).scalar_one()
    counter_columns = (
        ("tenants", "version"),
        ("users", "version"),
        ("platform_memberships", "version"),
        ("platform_memberships", "authz_version"),
        ("platform_roles", "version"),
        ("platform_role_permissions", "version"),
        ("platform_member_roles", "version"),
        ("platform_sessions", "version"),
        ("platform_sessions", "authz_version"),
        ("auth_challenges", "version"),
        ("auth_challenges", "attempts"),
        ("password_reset_tokens", "version"),
        ("permissions", "version"),
        ("menus", "version"),
        ("organizations", "version"),
        ("memberships", "version"),
        ("memberships", "authz_version"),
        ("tenant_domains", "version"),
        ("member_invitations", "version"),
        ("roles", "version"),
        ("role_permissions", "version"),
        ("member_roles", "version"),
        ("auth_sessions", "version"),
        ("auth_sessions", "authz_version"),
    )
    overflowing_counts = []
    for table, column in counter_columns:
        count = bind.execute(
            sa.text(
                f"SELECT COUNT(*) FROM `{table}` WHERE `{column}` > 2147483647"
            )
        ).scalar_one()
        if count:
            overflowing_counts.append(f"{table}.{column}={count}")

    if too_long or overflowing_counts:
        reasons = []
        if too_long:
            reasons.append("role_ids exceed the old 200-character column")
        if overflowing_counts:
            reasons.append(
                "unsigned counters exceed signed INT range: "
                + ", ".join(overflowing_counts)
            )
        raise RuntimeError(
            "T02 identity contract downgrade stopped: " + "; ".join(reasons)
        )
    for table, column in (
        ("users", "mfa_secret_ref"),
        ("auth_challenges", "pending_secret_ref"),
    ):
        op.alter_column(
            table,
            column,
            existing_type=mysql.VARCHAR(255, collation="ascii_bin"),
            type_=sa.String(length=255),
            existing_nullable=True,
        )
    op.drop_constraint("fk_member_invitations_org", "member_invitations", type_="foreignkey")
    op.drop_constraint("uq_organizations_single_root", "organizations", type_="unique")
    op.drop_column("organizations", "root_key")
    op.add_column(
        "member_invitations",
        sa.Column("role_ids_legacy", sa.String(200), nullable=True),
    )
    op.execute(
        "UPDATE member_invitations SET role_ids_legacy=CAST(role_ids AS CHAR)"
    )
    op.alter_column(
        "member_invitations",
        "role_ids_legacy",
        existing_type=sa.String(length=200),
        nullable=False,
    )
    op.drop_column("member_invitations", "role_ids")
    op.alter_column(
        "member_invitations",
        "role_ids_legacy",
        new_column_name="role_ids_json",
        existing_type=sa.String(length=200),
        existing_nullable=False,
    )
    for table in ("auth_challenges",):
        op.alter_column(
            table,
            "attempts",
            existing_type=mysql.INTEGER(unsigned=True),
            type_=sa.Integer(),
            existing_nullable=False,
        )
    for table in ("platform_memberships", "platform_sessions", "memberships", "auth_sessions"):
        op.alter_column(
            table,
            "authz_version",
            existing_type=mysql.INTEGER(unsigned=True),
            type_=sa.Integer(),
            existing_nullable=False,
        )
    for table in (
        "tenants",
        "users",
        "platform_memberships",
        "platform_roles",
        "platform_role_permissions",
        "platform_member_roles",
        "platform_sessions",
        "auth_challenges",
        "password_reset_tokens",
        "permissions",
        "menus",
        "organizations",
        "memberships",
        "tenant_domains",
        "member_invitations",
        "roles",
        "role_permissions",
        "member_roles",
        "auth_sessions",
    ):
        op.alter_column(
            table,
            "version",
            existing_type=mysql.INTEGER(unsigned=True),
            type_=sa.Integer(),
            existing_nullable=False,
        )
