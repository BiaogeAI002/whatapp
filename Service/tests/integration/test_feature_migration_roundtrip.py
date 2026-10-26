"""REV-001: feature migrations remove effective grants during downgrade."""

import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import make_url

_STEPS = (
    (
        "f6b8d0c3e5a7",
        (
            "keyword_rules.read",
            "keyword_rules.write",
            "keyword_hits.read",
            "keyword_scan.run",
        ),
    ),
    ("e5a7c9b2d4f6", ("quick_replies.read", "quick_replies.write")),
    ("d4f6a8b1c3e5", ("api_requests.read", "api_usage.read")),
    (
        "c3e5f7a9b2d4",
        ("api_keys.read", "api_keys.create", "api_keys.rotate", "api_keys.revoke"),
    ),
    ("b2d4e6f8a1c3", ("messages.send",)),
    (
        "a1f3c9d7e2b4",
        ("messages.read", "conversations.create", "conversations.update", "conversations.assign"),
    ),
    (
        "20261012audit",
        ("connections.read", "connections.create", "connections.update", "connections.revoke"),
    ),
)


def test_feature_downgrades_remove_role_grants_and_upgrade_cleanly():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_rev001_roundtrip_{uuid.uuid4().hex[:12]}_test"
    server_engine = create_engine(base_url.set(database=None))
    isolated_url = base_url.set(database=database_name)
    isolated_url_text = isolated_url.render_as_string(hide_password=False)
    previous_url = os.environ.get("DATABASE_URL")

    with server_engine.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE DATABASE `{database_name}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
        )

    os.environ["DATABASE_URL"] = isolated_url_text
    cfg = Config()
    cfg.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parents[2] / "migrations"),
    )
    cfg.set_main_option("sqlalchemy.url", isolated_url_text)
    engine = create_engine(isolated_url, pool_pre_ping=True)

    try:
        command.upgrade(cfg, "head")
        tenant_id = str(uuid.uuid4())
        role_id = str(uuid.uuid4())
        now = datetime.now(UTC).replace(tzinfo=None)
        all_codes = tuple(code for _, codes in _STEPS for code in codes)
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO tenants "
                    "(id,created_at,updated_at,version,code,name,status,timezone) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),:now,:now,1,:code,"
                    "'REV-001','active','UTC')"
                ),
                {"tenant": tenant_id, "now": now, "code": f"rev001-{uuid.uuid4().hex[:8]}"},
            )
            connection.execute(
                text(
                    "INSERT INTO roles "
                    "(tenant_id,id,created_at,updated_at,version,name,enabled) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:role,'-','')),:now,:now,1,'all-features',1)"
                ),
                {"tenant": tenant_id, "role": role_id, "now": now},
            )
            for code in all_codes:
                connection.execute(
                    text(
                        "INSERT INTO role_permissions "
                        "(tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
                        "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                        "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                        "UNHEX(REPLACE(:role,'-','')),:code)"
                    ),
                    {
                        "tenant": tenant_id,
                        "id": str(uuid.uuid4()),
                        "role": role_id,
                        "now": now,
                        "code": code,
                    },
                )

        command.downgrade(cfg, "a2f14c0d1e23")
        for target, removed_codes in _STEPS:
            command.downgrade(cfg, target)
            with engine.connect() as connection:
                remaining_grants = connection.execute(
                    text(
                        "SELECT permission_code FROM role_permissions "
                        "WHERE permission_code IN :codes"
                    ).bindparams(bindparam("codes", expanding=True)),
                    {"codes": removed_codes},
                ).scalars().all()
                remaining_catalog = connection.execute(
                    text(
                        "SELECT code FROM permissions WHERE code IN :codes"
                    ).bindparams(bindparam("codes", expanding=True)),
                    {"codes": removed_codes},
                ).scalars().all()
            assert remaining_grants == []
            assert remaining_catalog == []

        command.upgrade(cfg, "head")
        command.check(cfg)
    finally:
        engine.dispose()
        if previous_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous_url
        with server_engine.begin() as connection:
            connection.exec_driver_sql(f"DROP DATABASE IF EXISTS `{database_name}`")
        server_engine.dispose()
