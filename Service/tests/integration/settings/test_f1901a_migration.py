"""F19.01-A migration, permission and existing-tenant backfill."""

import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.modules.settings.registry import BRANDING


def test_branding_registry_declares_its_validation_mode():
    assert BRANDING.validation_mode == "pure"


def test_migration_backfills_existing_tenant(db_engine, clean_tables):
    cfg = Config()
    cfg.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parents[3] / "migrations"),
    )
    cfg.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    command.downgrade(cfg, "b8f3d1a6c942")

    tenant_id = str(uuid.uuid4())
    current = datetime.now(UTC).replace(tzinfo=None)
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO tenants "
                "(id,created_at,updated_at,version,code,name,description,"
                "status,timezone,expires_at) VALUES "
                "(UNHEX(REPLACE(:id,'-','')),:now,:now,1,:code,:name,:desc,"
                "'active','Asia/Shanghai',NULL)"
            ),
            {
                "id": tenant_id,
                "now": current,
                "code": f"migration-{uuid.uuid4().hex[:8]}",
                "name": "迁移品牌",
                "desc": "迁移描述",
            },
        )

    command.upgrade(cfg, "head")

    assert {
        "configuration_heads",
        "configuration_revisions",
        "settings",
    } <= set(inspect(db_engine).get_table_names())
    with db_engine.connect() as connection:
        head = connection.execute(
            text(
                "SELECT namespace,active_revision,version "
                "FROM configuration_heads "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant_id},
        ).one()
        revision = connection.execute(
            text(
                "SELECT revision,base_version,validation,origin,active,"
                "JSON_UNQUOTE(JSON_EXTRACT(`values`,'$.system_name')),"
                "JSON_UNQUOTE(JSON_EXTRACT(`values`,'$.description')) "
                "FROM configuration_revisions "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant_id},
        ).one()
        entries = dict(
            connection.execute(
                text(
                    "SELECT `key`,JSON_UNQUOTE(value) FROM settings "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
                ),
                {"tenant": tenant_id},
            ).all()
        )
        permissions = set(
            connection.execute(
                text(
                    "SELECT code FROM permissions "
                    "WHERE code IN ('settings.read','settings.write')"
                )
            ).scalars()
        )
    assert tuple(head) == ("branding", 1, 1)
    assert tuple(revision) == (
        1,
        0,
        "passed",
        "initial",
        1,
        "迁移品牌",
        "迁移描述",
    )
    assert entries == {
        "system_name": "迁移品牌",
        "description": "迁移描述",
        "footer_text": "",
        "footer_link": "",
        "copyright": "",
        "filing_number": "",
    }
    assert permissions == {"settings.read", "settings.write"}
