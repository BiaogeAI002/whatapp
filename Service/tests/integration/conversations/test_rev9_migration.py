"""T04-A rev9：会话域物理结构、权限、菜单和关键唯一约束。"""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev9_engine():
    """独立 schema 升级到当前 head，避免和共享业务库相互影响。"""

    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_t04_rev9_{uuid.uuid4().hex[:12]}_test"
    server_engine = create_engine(base_url.set(database=None))
    isolated_url = base_url.set(database=database_name)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("DATABASE_URL", isolated_url.render_as_string(hide_password=False))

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
    cfg.set_main_option("sqlalchemy.url", isolated_url.render_as_string(hide_password=False))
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


def test_rev9_conversation_schema_and_seed_data(isolated_rev9_engine):
    inspector = inspect(isolated_rev9_engine)
    table_names = set(inspector.get_table_names())
    expected_tables = {
        "contacts",
        "contact_identities",
        "conversations",
        "conversation_assignments",
        "conversation_reads",
        "messages",
    }
    assert expected_tables <= table_names

    contacts_columns = {
        column["name"]: column for column in inspector.get_columns("contacts")
    }
    assert {
        "phone_e164",
        "display_name",
        "source",
        "suppressed",
        "erased_at",
    } <= set(contacts_columns)
    assert contacts_columns["phone_e164"]["nullable"] is True

    identity_columns = {
        column["name"]: column for column in inspector.get_columns("contact_identities")
    }
    assert {
        "tenant_id",
        "id",
        "created_at",
        "updated_at",
        "version",
        "contact_id",
        "identity_type",
        "external_id",
        "first_seen_at",
        "last_seen_at",
    } == set(identity_columns)
    assert identity_columns["first_seen_at"]["nullable"] is False
    assert identity_columns["last_seen_at"]["nullable"] is False

    conversation_columns = {
        column["name"]: column for column in inspector.get_columns("conversations")
    }
    assert {
        "connection_id",
        "contact_id",
        "external_chat_id",
        "last_message_at",
        "last_inbound_at",
        "last_message_seq",
        "archived",
        "starred",
    } <= set(conversation_columns)
    assert conversation_columns["last_message_seq"]["nullable"] is False

    read_columns = {
        column["name"]: column for column in inspector.get_columns("conversation_reads")
    }
    assert {
        "tenant_id",
        "id",
        "created_at",
        "updated_at",
        "version",
        "conversation_id",
        "membership_id",
        "last_read_seq",
    } == set(read_columns)
    assert read_columns["last_read_seq"]["nullable"] is False

    message_columns = {
        column["name"]: column for column in inspector.get_columns("messages")
    }
    assert {
        "tenant_id",
        "id",
        "created_at",
        "updated_at",
        "version",
        "conversation_id",
        "connection_id",
        "seq",
        "direction",
        "kind",
        "body",
        "caption",
        "file_id",
        "external_message_id",
        "status",
        "occurred_at",
        "error_code",
    } == set(message_columns)

    with isolated_rev9_engine.connect() as connection:
        permission_codes = set(
            connection.execute(
                text(
                    "SELECT code FROM permissions WHERE code IN "
                    "('messages.read','conversations.create','conversations.update','conversations.assign')"
                )
            ).scalars()
        )
        menu_rows = connection.execute(
            text(
                "SELECT code, route_name, permission_code FROM menus "
                "WHERE code = 'menu.conversations'"
            )
        ).mappings().all()

    assert permission_codes == {
        "messages.read",
        "conversations.create",
        "conversations.update",
        "conversations.assign",
    }
    assert menu_rows == [
        {
            "code": "menu.conversations",
            "route_name": "conversations",
            "permission_code": "messages.read",
        }
    ]


def test_rev9_unique_keys(isolated_rev9_engine):
    inspector = inspect(isolated_rev9_engine)

    contacts_constraints = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("contacts")
    }
    identity_constraints = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("contact_identities")
    }
    conversation_constraints = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("conversations")
    }
    assignment_constraints = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("conversation_assignments")
    }
    read_constraints = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("conversation_reads")
    }
    message_constraints = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("messages")
    }

    assert ("tenant_id", "phone_e164") in contacts_constraints
    assert ("tenant_id", "identity_type", "external_id") in identity_constraints
    assert ("tenant_id", "connection_id", "contact_id") in conversation_constraints
    assert ("tenant_id", "connection_id", "external_chat_id") in conversation_constraints
    assert ("tenant_id", "conversation_id") in assignment_constraints
    assert ("tenant_id", "conversation_id", "membership_id") in read_constraints
    assert ("tenant_id", "conversation_id", "seq") in message_constraints
    assert ("tenant_id", "connection_id", "external_message_id") in message_constraints
