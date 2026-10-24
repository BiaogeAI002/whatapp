"""T05-B rev12：API 请求观测权限与查询索引。"""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev12_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_t05b_rev12_{uuid.uuid4().hex[:12]}_test"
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


def test_rev12_seeds_read_permissions_menu_and_query_indexes(
    isolated_rev12_engine,
):
    inspector = inspect(isolated_rev12_engine)
    indexes = {
        row["name"] for row in inspector.get_indexes("api_requests")
    }
    assert {
        "ix_api_requests_tenant_actor_created",
        "ix_api_requests_tenant_route_created",
    } <= indexes

    with isolated_rev12_engine.connect() as connection:
        codes = set(
            connection.execute(
                text(
                    "SELECT code FROM permissions "
                    "WHERE code IN ('api_requests.read','api_usage.read')"
                )
            ).scalars()
        )
        menu = connection.execute(
            text(
                "SELECT route_name,permission_code FROM menus "
                "WHERE code='menu.api-requests'"
            )
        ).mappings().one()

    assert codes == {"api_requests.read", "api_usage.read"}
    assert menu == {
        "route_name": "api-requests",
        "permission_code": "api_requests.read",
    }
