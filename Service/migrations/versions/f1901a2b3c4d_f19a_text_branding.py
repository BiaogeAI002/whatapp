"""F19.01-A tenant text branding configuration."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.dialects.mysql import INTEGER as MySQLInteger
from sqlalchemy.dialects.mysql import VARCHAR

revision: str = "f1901a2b3c4d"
down_revision: str | Sequence[str] | None = "b8f3d1a6c942"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ACTIVE_REVISION = "CASE WHEN active THEN namespace ELSE NULL END"


def _id_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.BINARY(16), nullable=False),
        sa.Column("created_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("updated_at", MySQLDateTime(fsp=6), nullable=False),
        sa.Column("version", MySQLInteger(unsigned=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "configuration_revisions",
        sa.Column("tenant_id", sa.BINARY(16), nullable=False),
        sa.Column("namespace", VARCHAR(40), nullable=False),
        sa.Column("revision", MySQLInteger(unsigned=True), nullable=False),
        sa.Column("base_version", MySQLInteger(unsigned=True), nullable=False),
        sa.Column("values", sa.JSON(), nullable=False),
        sa.Column("validation", VARCHAR(10), nullable=False),
        sa.Column("validation_errors", sa.JSON(), nullable=False),
        sa.Column("origin", VARCHAR(12), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column(
            "active_key",
            VARCHAR(40),
            sa.Computed(_ACTIVE_REVISION, persisted=True),
            nullable=True,
        ),
        sa.Column("created_by", sa.BINARY(16), nullable=True),
        sa.Column("validated_at", MySQLDateTime(fsp=6), nullable=True),
        sa.Column("validation_job_id", sa.BINARY(16), nullable=True),
        *_id_columns(),
        sa.CheckConstraint(
            "revision >= 1 AND base_version >= 0",
            name="chk_configuration_revisions_numbers",
        ),
        sa.CheckConstraint(
            "validation IN ('pending','passed','failed')",
            name="chk_configuration_revisions_validation",
        ),
        sa.CheckConstraint(
            "origin IN ('initial','candidate','defaults','rollback')",
            name="chk_configuration_revisions_origin",
        ),
        sa.CheckConstraint(
            "NOT active OR validation='passed'",
            name="chk_configuration_revisions_active_passed",
        ),
        sa.CheckConstraint(
            "(origin='initial' AND created_by IS NULL AND validation='passed') "
            "OR (origin<>'initial' AND created_by IS NOT NULL)",
            name="chk_configuration_revisions_initial_shape",
        ),
        sa.CheckConstraint(
            "(validation='failed' AND JSON_LENGTH(validation_errors)>0) "
            "OR (validation IN ('pending','passed') "
            "AND JSON_LENGTH(validation_errors)=0)",
            name="chk_configuration_revisions_validation_shape",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["memberships.tenant_id", "memberships.id"],
            name="fk_configuration_revisions_created_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "validation_job_id"],
            ["job_runs.tenant_id", "job_runs.id"],
            name="fk_configuration_revisions_validation_job",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_configuration_revisions_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "namespace",
            "revision",
            name="uq_configuration_revisions_number",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "namespace",
            "active_key",
            name="uq_configuration_revisions_namespace_active",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "validation_job_id",
            name="uq_configuration_revisions_validation_job",
        ),
    )
    op.create_index(
        "ix_configuration_revisions_tenant_namespace_created",
        "configuration_revisions",
        ["tenant_id", "namespace", "created_at", "id"],
    )

    op.create_table(
        "configuration_heads",
        sa.Column("tenant_id", sa.BINARY(16), nullable=False),
        sa.Column("namespace", VARCHAR(40), nullable=False),
        sa.Column("active_revision", MySQLInteger(unsigned=True), nullable=False),
        *_id_columns(),
        sa.CheckConstraint(
            "active_revision >= 1",
            name="chk_configuration_heads_active_revision",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "namespace", "active_revision"],
            [
                "configuration_revisions.tenant_id",
                "configuration_revisions.namespace",
                "configuration_revisions.revision",
            ],
            name="fk_configuration_heads_active_revision",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_configuration_heads_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "namespace",
            name="uq_configuration_heads_tenant_namespace",
        ),
    )

    op.create_table(
        "settings",
        sa.Column("tenant_id", sa.BINARY(16), nullable=False),
        sa.Column("namespace", VARCHAR(40), nullable=False),
        sa.Column("key", VARCHAR(80), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        *_id_columns(),
        sa.ForeignKeyConstraint(
            ["tenant_id", "namespace"],
            ["configuration_heads.tenant_id", "configuration_heads.namespace"],
            name="fk_settings_configuration_head",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_settings_tenant",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(
            "tenant_id",
            "namespace",
            "key",
            name="uq_settings_tenant_namespace_key",
        ),
    )

    for permission_id, code, description in (
        (
            "00000000-0000-4000-8000-000000000220",
            "settings.read",
            "M 读取租户配置",
        ),
        (
            "00000000-0000-4000-8000-000000000221",
            "settings.write",
            "M 管理租户配置",
        ),
    ):
        op.execute(
            "INSERT INTO permissions "
            "(id,created_at,updated_at,version,code,description) VALUES "
            f"(UNHEX(REPLACE('{permission_id}','-','')),UTC_TIMESTAMP(6),"
            f"UTC_TIMESTAMP(6),1,'{code}','{description}')"
        )
    op.execute(
        "INSERT INTO menus "
        "(id,created_at,updated_at,version,code,parent_code,route_name,"
        "permission_code,sort) VALUES "
        "(UNHEX(REPLACE('00000000-0000-4000-8000-000000000222','-','')),"
        "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,'menu.settings',NULL,"
        "'settings','settings.read',65)"
    )

    op.execute(
        """
        INSERT INTO configuration_revisions
          (tenant_id,namespace,revision,base_version,`values`,validation,
           validation_errors,origin,active,created_by,validated_at,
           validation_job_id,id,created_at,updated_at,version)
        SELECT
          t.id,'branding',1,0,
          JSON_OBJECT(
            'system_name',t.name,
            'description',COALESCE(t.description,''),
            'footer_text','',
            'footer_link','',
            'copyright','',
            'filing_number',''
          ),
          'passed',JSON_ARRAY(),'initial',1,NULL,UTC_TIMESTAMP(6),NULL,
          UUID_TO_BIN(UUID()),UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1
        FROM tenants t
        """
    )
    op.execute(
        """
        INSERT INTO configuration_heads
          (tenant_id,namespace,active_revision,id,created_at,updated_at,version)
        SELECT tenant_id,'branding',1,UUID_TO_BIN(UUID()),
               UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1
        FROM configuration_revisions
        WHERE namespace='branding' AND revision=1 AND origin='initial'
        """
    )
    for key, expression in (
        ("system_name", "t.name"),
        ("description", "COALESCE(t.description,'')"),
        ("footer_text", "''"),
        ("footer_link", "''"),
        ("copyright", "''"),
        ("filing_number", "''"),
    ):
        op.execute(
            f"""
            INSERT INTO settings
              (tenant_id,namespace,`key`,value,id,created_at,updated_at,version)
            SELECT t.id,'branding','{key}',JSON_QUOTE({expression}),
                   UUID_TO_BIN(UUID()),UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1
            FROM tenants t
            """
        )


def downgrade() -> None:
    op.execute("DELETE FROM menus WHERE code='menu.settings'")
    op.execute(
        "DELETE FROM role_permissions "
        "WHERE permission_code IN ('settings.read','settings.write')"
    )
    op.execute(
        "DELETE FROM permissions "
        "WHERE code IN ('settings.read','settings.write')"
    )
    op.drop_table("settings")
    op.drop_table("configuration_heads")
    op.drop_table("configuration_revisions")
