"""DEC05 rev17 retention indexes on real MySQL."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url

EXPECTED_INDEXES = {
    "auth_sessions": {
        "ix_auth_sessions_retention_expiry": ["expires_at", "id"],
        "ix_auth_sessions_retention_status": ["status", "updated_at", "id"],
    },
    "platform_sessions": {
        "ix_platform_sessions_retention_expiry": ["expires_at", "id"],
        "ix_platform_sessions_retention_status": ["status", "updated_at", "id"],
    },
    "auth_challenges": {
        "ix_auth_challenges_retention_expiry": ["expires_at", "id"],
        "ix_auth_challenges_retention_status": ["status", "updated_at", "id"],
        "ix_auth_challenges_retention_consumed": ["consumed_at", "id"],
    },
    "support_sessions": {
        "ix_support_sessions_retention_expiry": ["expires_at", "id"],
        "ix_support_sessions_retention_status": ["status", "updated_at", "id"],
    },
    "support_access_requests": {
        "ix_support_requests_retention_decision": ["decision", "updated_at", "id"],
    },
    "support_access_grants": {
        "ix_support_grants_retention_expiry": ["expires_at", "id"],
        "ix_support_grants_retention_revoked": ["revoked_at", "id"],
    },
    "audit_logs": {
        "ix_audit_logs_retention_created": ["created_at", "id"],
    },
    "keyword_hits": {
        "ix_keyword_hits_retention_matched": ["matched_at", "id"],
    },
    "keyword_rule_versions": {
        "ix_keyword_rule_versions_retention_created": [
            "created_at",
            "tenant_id",
            "id",
        ],
    },
    "keyword_scan_runs": {
        "ix_keyword_scan_runs_retention_updated": ["updated_at", "id"],
    },
}


@pytest.fixture(scope="module")
def isolated_rev17_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_dec05_rev17_{uuid.uuid4().hex[:12]}_test"
    server_engine = create_engine(base_url.set(database=None))
    isolated_url = base_url.set(database=database_name)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("DATABASE_URL", isolated_url.render_as_string(hide_password=False))
    with server_engine.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE DATABASE `{database_name}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
        )
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[3] / "migrations")
    )
    config.set_main_option(
        "sqlalchemy.url", isolated_url.render_as_string(hide_password=False)
    )
    command.upgrade(config, "head")
    engine = create_engine(isolated_url, pool_pre_ping=True)
    try:
        yield engine, config
    finally:
        engine.dispose()
        monkeypatch.undo()
        with server_engine.begin() as connection:
            connection.exec_driver_sql(f"DROP DATABASE IF EXISTS `{database_name}`")
        server_engine.dispose()


def test_rev17_retention_indexes_round_trip(isolated_rev17_engine):
    engine, config = isolated_rev17_engine

    for table_name, expected in EXPECTED_INDEXES.items():
        indexes = {
            row["name"]: row["column_names"]
            for row in inspect(engine).get_indexes(table_name)
        }
        for index_name, columns in expected.items():
            assert indexes[index_name] == columns

    command.downgrade(config, "b3e16f1a2c45")
    for table_name, expected in EXPECTED_INDEXES.items():
        actual = {row["name"] for row in inspect(engine).get_indexes(table_name)}
        assert set(expected).isdisjoint(actual)

    command.upgrade(config, "head")
    command.check(config)
