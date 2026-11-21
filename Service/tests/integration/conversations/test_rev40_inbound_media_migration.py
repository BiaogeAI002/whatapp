"""F06.02B inbound media migration preserves live private File mappings."""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select

from app import db
from app.modules.conversations.models import MessageAttachment


def _config() -> Config:
    config = Config()
    config.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parents[3] / "migrations"),
    )
    config.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    return config


def test_rev40_refuses_downgrade_while_media_metadata_exists(
    inbound_media_setup,
    db_engine,
):
    with db.session() as session:
        assert (
            session.scalar(select(func.count()).select_from(MessageAttachment))
            == 1
        )

    config = _config()
    try:
        with pytest.raises(RuntimeError, match="message_attachment"):
            command.downgrade(config, "b8f3d1a6c942")
    finally:
        command.upgrade(config, "head")

    assert "message_attachments" in inspect(db_engine).get_table_names()


def test_rev40_empty_schema_still_roundtrips(clean_tables, db_engine):
    config = _config()
    command.downgrade(config, "b8f3d1a6c942")
    assert "message_attachments" not in inspect(db_engine).get_table_names()

    command.upgrade(config, "head")
    assert "message_attachments" in inspect(db_engine).get_table_names()
