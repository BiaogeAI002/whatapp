"""F21.03-A privacy request schema, permissions and menu."""

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from app.modules.privacy.models import PrivacyRequest
from app.modules.privacy.schemas import PrivacyRequestView


@pytest.fixture(scope="module")
def isolated_rev33_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2103a_rev33_{uuid.uuid4().hex[:12]}_test"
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


def test_privacy_request_is_declared_on_model_and_dto():
    assert "privacy_requests" == PrivacyRequest.__tablename__
    for field in (
        "subject_type",
        "subject_id",
        "action",
        "reason",
        "decision",
        "requested_by",
        "job_id",
        "decided_by",
        "decided_at",
        "decision_reason",
    ):
        assert field in PrivacyRequest.__table__.columns
        assert field in PrivacyRequestView.model_fields


def test_rev33_adds_privacy_table_permissions_menu_and_roundtrips(
    isolated_rev33_engine,
):
    engine, config = isolated_rev33_engine
    inspector = inspect(engine)
    assert "privacy_requests" in inspector.get_table_names()
    columns = {
        column["name"]: column
        for column in inspector.get_columns("privacy_requests")
    }
    assert columns["decision"]["nullable"] is False
    assert columns["decided_by"]["nullable"] is True
    assert columns["job_id"]["nullable"] is True

    with engine.connect() as connection:
        permissions = set(
            connection.execute(
                text(
                    "SELECT code FROM permissions "
                    "WHERE code IN ('privacy.review','privacy.approve')"
                )
            ).scalars()
        )
        menu = connection.execute(
            text(
                "SELECT route_name,permission_code FROM menus "
                "WHERE code='menu.privacy'"
            )
        ).one()
    assert permissions == {"privacy.review", "privacy.approve"}
    assert tuple(menu) == ("privacy", "privacy.review")

    command.downgrade(config, "b7c2d9e3f104")
    downgraded = inspect(engine)
    assert "privacy_requests" not in downgraded.get_table_names()
    command.upgrade(config, "head")
    # CLI 必须在 fresh process 注册 privacy models，避免测试已导入模型而掩盖 metadata 漏注册。
    cli_check = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "check"],
        cwd=Path(__file__).resolve().parents[3],
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert cli_check.returncode == 0, cli_check.stderr + cli_check.stdout
