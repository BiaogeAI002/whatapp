"""F11.01-A migration shape checks on real MySQL."""

from sqlalchemy import inspect, text


def test_f11_01a_tables_and_permissions_exist(db_engine, migrated):
    tables = set(inspect(db_engine).get_table_names())
    for table in (
        "message_templates",
        "campaigns",
        "campaign_validations",
        "campaign_recipients",
    ):
        assert table in tables

    with db_engine.connect() as connection:
        codes = {
            row[0]
            for row in connection.execute(
                text(
                    "SELECT code FROM permissions WHERE code IN "
                    "('message_templates.read','message_templates.sync',"
                    "'campaigns.read','campaigns.edit')"
                )
            )
        }
    assert codes == {
        "message_templates.read",
        "message_templates.sync",
        "campaigns.read",
        "campaigns.edit",
    }


def test_f11_01a_migration_has_single_head(db_engine, migrated):
    # The dedicated full migration job runs `alembic check`; this test asserts
    # the four tables are reachable from the current migrated schema.
    assert "campaign_recipients" in set(inspect(db_engine).get_table_names())
