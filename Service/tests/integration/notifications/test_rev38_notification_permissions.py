"""Rev38 notification permissions and menu migration."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev38_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2101d_rev38_{uuid.uuid4().hex[:12]}_test"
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
    config = Config()
    config.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parents[3] / "migrations"),
    )
    config.set_main_option(
        "sqlalchemy.url",
        isolated_url.render_as_string(hide_password=False),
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


def test_rev38_seeds_notification_permissions_and_roundtrips(
    isolated_rev38_engine,
):
    engine, config = isolated_rev38_engine
    with engine.connect() as connection:
        permissions = dict(
            connection.execute(
                text(
                    "SELECT code,description FROM permissions "
                    "WHERE code IN ('notifications.read','notifications.retry')"
                )
            ).all()
        )
        menu = connection.execute(
            text(
                "SELECT route_name,permission_code FROM menus "
                "WHERE code='menu.notification-logs'"
            )
        ).one()
    assert permissions == {
        "notifications.read": "M 读取本租户通知记录",
        "notifications.retry": "M 重试明确失败的通知",
    }
    assert tuple(menu) == ("notification-logs", "notifications.read")

    command.downgrade(config, "f2101d4c7a91")
    with engine.connect() as connection:
        remaining = connection.execute(
            text(
                "SELECT COUNT(*) FROM permissions WHERE code IN "
                "('notifications.read','notifications.retry')"
            )
        ).scalar_one()
        menu_count = connection.execute(
            text("SELECT COUNT(*) FROM menus WHERE code='menu.notification-logs'")
        ).scalar_one()
    assert remaining == 0
    assert menu_count == 0

    command.upgrade(config, "head")
    command.check(config)
