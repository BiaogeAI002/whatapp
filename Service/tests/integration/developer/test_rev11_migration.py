"""T05-A rev11：API key、持久幂等与最小 K 请求记录。"""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev11_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_t05a_rev11_{uuid.uuid4().hex[:12]}_test"
    server_engine = create_engine(base_url.set(database=None))
    isolated_url = base_url.set(database=database_name)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv(
        "DATABASE_URL",
        isolated_url.render_as_string(hide_password=False),
    )

    with server_engine.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE DATABASE `{database_name}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
        )
    cfg = Config()
    cfg.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parents[3] / "migrations"),
    )
    cfg.set_main_option(
        "sqlalchemy.url",
        isolated_url.render_as_string(hide_password=False),
    )
    command.upgrade(cfg, "head")
    engine = create_engine(isolated_url, pool_pre_ping=True)

    try:
        yield engine
    finally:
        engine.dispose()
        monkeypatch.undo()
        with server_engine.begin() as connection:
            connection.exec_driver_sql(f"DROP DATABASE IF EXISTS `{database_name}`")
        server_engine.dispose()


def test_rev11_api_key_schema_and_seed_data(isolated_rev11_engine):
    inspector = inspect(isolated_rev11_engine)
    assert {
        "api_keys",
        "idempotency_records",
        "api_requests",
    } <= set(inspector.get_table_names())

    api_key_columns = {
        column["name"]: column for column in inspector.get_columns("api_keys")
    }
    assert {
        "tenant_id",
        "id",
        "created_at",
        "updated_at",
        "version",
        "name",
        "prefix",
        "secret_hash",
        "scopes",
        "resource_scope",
        "status",
        "expires_at",
        "created_by",
    } == set(api_key_columns)
    assert api_key_columns["prefix"]["nullable"] is False
    assert api_key_columns["secret_hash"]["nullable"] is False

    idempotency_columns = {
        column["name"]
        for column in inspector.get_columns("idempotency_records")
    }
    assert {
        "tenant_id",
        "id",
        "actor_type",
        "actor_id",
        "operation",
        "key",
        "request_hash",
        "resource_id",
        "http_status",
        "expires_at",
    } <= idempotency_columns

    request_columns = {
        column["name"] for column in inspector.get_columns("api_requests")
    }
    assert {
        "tenant_id",
        "id",
        "api_key_id",
        "actor_id",
        "route",
        "method",
        "status_code",
        "duration_ms",
        "trace_id",
    } <= request_columns

    with isolated_rev11_engine.connect() as connection:
        permissions = set(
            connection.execute(
                text(
                    "SELECT code FROM permissions WHERE code IN "
                    "('api_keys.read','api_keys.create',"
                    "'api_keys.rotate','api_keys.revoke')"
                )
            ).scalars()
        )
        menu = connection.execute(
            text(
                "SELECT route_name,permission_code FROM menus "
                "WHERE code='menu.api-keys'"
            )
        ).mappings().one()
    assert permissions == {
        "api_keys.read",
        "api_keys.create",
        "api_keys.rotate",
        "api_keys.revoke",
    }
    assert menu == {
        "route_name": "api-keys",
        "permission_code": "api_keys.read",
    }


def test_rev11_uniques_and_status_constraints(isolated_rev11_engine):
    inspector = inspect(isolated_rev11_engine)
    api_key_uniques = {
        tuple(item["column_names"])
        for item in inspector.get_unique_constraints("api_keys")
    }
    idempotency_uniques = {
        tuple(item["column_names"])
        for item in inspector.get_unique_constraints("idempotency_records")
    }
    assert ("prefix",) in api_key_uniques
    assert (
        "tenant_id",
        "actor_type",
        "actor_id",
        "operation",
        "key",
    ) in idempotency_uniques

    api_key_checks = " ".join(
        str(item.get("sqltext", ""))
        for item in inspector.get_check_constraints("api_keys")
    )
    assert "active" in api_key_checks
    assert "revoked" in api_key_checks
    assert "expired" in api_key_checks
