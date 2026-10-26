"""F07.01-A rev18 web-support schema on real MySQL."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev18_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f0701a_rev18_{uuid.uuid4().hex[:12]}_test"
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


def test_rev18_web_support_schema_and_seed(isolated_rev18_engine):
    engine, config = isolated_rev18_engine
    inspector = inspect(engine)

    assert {
        "visitor_conversations",
        "visitor_messages",
        "visitor_conversation_views",
    } <= set(inspector.get_table_names())

    conversation_columns = {
        row["name"]: row for row in inspector.get_columns("visitor_conversations")
    }
    assert {
        "visitor_session_id",
        "publication_id",
        "previous_conversation_id",
        "assignee_id",
        "status",
        "last_message_seq",
        "last_message_at",
    } <= set(conversation_columns)
    assert conversation_columns["version"]["type"].unsigned is True

    conversation_indexes = {
        row["name"]: row["column_names"]
        for row in inspector.get_indexes("visitor_conversations")
    }
    assert conversation_indexes[
        "ix_visitor_conversations_tenant_status_created"
    ] == ["tenant_id", "status", "created_at"]
    assert conversation_indexes[
        "ix_visitor_conversations_tenant_assignee_status"
    ] == ["tenant_id", "assignee_id", "status"]
    assert conversation_indexes[
        "ix_visitor_conversations_tenant_last_message"
    ] == ["tenant_id", "last_message_at", "id"]

    message_uniques = {
        row["name"]: row["column_names"]
        for row in inspector.get_unique_constraints("visitor_messages")
    }
    assert message_uniques[
        "uq_visitor_messages_client"
    ] == [
        "tenant_id",
        "conversation_id",
        "sender_type",
        "sender_id",
        "client_message_id",
    ]
    assert message_uniques["uq_visitor_messages_seq"] == [
        "tenant_id",
        "conversation_id",
        "seq",
    ]
    assert next(
        row for row in inspector.get_columns("visitor_messages")
        if row["name"] == "version"
    )["type"].unsigned is True

    view_uniques = {
        row["name"]: row["column_names"]
        for row in inspector.get_unique_constraints("visitor_conversation_views")
    }
    assert view_uniques["uq_visitor_views_member_conversation"] == [
        "tenant_id",
        "membership_id",
        "conversation_id",
    ]
    assert next(
        row for row in inspector.get_columns("visitor_conversation_views")
        if row["name"] == "version"
    )["type"].unsigned is True

    with engine.connect() as connection:
        permission_codes = {
            row.code
            for row in connection.execute(
                text(
                    "SELECT code FROM permissions "
                    "WHERE code LIKE 'visitor_conversations.%'"
                )
            )
        }
        menu = connection.execute(
            text(
                "SELECT route_name, permission_code FROM menus "
                "WHERE code='menu.customer-service'"
            )
        ).one()
    assert permission_codes == {
        "visitor_conversations.read",
        "visitor_conversations.write",
        "visitor_conversations.assign",
    }
    assert tuple(menu) == ("customer-service", "visitor_conversations.read")

    command.downgrade(config, "c4f7a9b1d2e3")
    assert {
        "visitor_conversations",
        "visitor_messages",
        "visitor_conversation_views",
    }.isdisjoint(set(inspect(engine).get_table_names()))
    command.upgrade(config, "head")
    command.check(config)
