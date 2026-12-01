"""F11.03-B 迁移：dataset 枚举扩展与降级守卫（真实 MySQL 独立库）。"""

import uuid
from datetime import UTC, datetime

import pytest
from alembic import command
from sqlalchemy import text

PREVIOUS_REVISION = "f1701a2c4d6e"


def _insert_campaign_report_row(engine) -> None:
    now = datetime.now(UTC).replace(tzinfo=None)
    with engine.begin() as connection:
        connection.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        connection.execute(
            text(
                "INSERT INTO export_jobs "
                "(tenant_id,id,job_id,dataset,requested_by,filters,fields,"
                "file_id,expires_at,created_at,updated_at,version) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),UNHEX(REPLACE(:job,'-','')),"
                "'campaign_report',UNHEX(REPLACE(:member,'-','')),"
                "JSON_OBJECT('campaign_id',:campaign,'status',NULL),"
                "JSON_ARRAY('contact_display_name','phone_masked'),NULL,"
                ":expires,:now,:now,1)"
            ),
            {
                "tenant": str(uuid.uuid4()),
                "id": str(uuid.uuid4()),
                "job": str(uuid.uuid4()),
                "member": str(uuid.uuid4()),
                "campaign": str(uuid.uuid4()),
                "expires": now,
                "now": now,
            },
        )
        connection.execute(text("SET FOREIGN_KEY_CHECKS=1"))


def test_campaign_report_dataset_migration_roundtrip_and_guard(
    isolated_export_migration_engine,
):
    engine, config = isolated_export_migration_engine

    # 干净库：降级到上一版再升回 head，枚举收窄/扩展都可逆。
    command.downgrade(config, PREVIOUS_REVISION)
    command.upgrade(config, "head")

    _insert_campaign_report_row(engine)

    # 有存量 campaign_report 行时，降级必须在任何 DDL 之前拒绝。
    with pytest.raises(RuntimeError, match="campaign_report"):
        command.downgrade(config, PREVIOUS_REVISION)

    with engine.connect() as connection:
        check_clause = connection.execute(
            text(
                "SELECT cc.CHECK_CLAUSE FROM information_schema.TABLE_CONSTRAINTS tc "
                "JOIN information_schema.CHECK_CONSTRAINTS cc "
                "ON cc.CONSTRAINT_SCHEMA=tc.CONSTRAINT_SCHEMA "
                "AND cc.CONSTRAINT_NAME=tc.CONSTRAINT_NAME "
                "WHERE tc.CONSTRAINT_SCHEMA=DATABASE() "
                "AND tc.TABLE_NAME='export_jobs' "
                "AND tc.CONSTRAINT_NAME='chk_export_jobs_dataset'"
            )
        ).scalar_one()
    assert "campaign_report" in check_clause

    with engine.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM export_jobs "
                "WHERE CAST(dataset AS BINARY)=CAST('campaign_report' AS BINARY)"
            )
        )
    command.downgrade(config, PREVIOUS_REVISION)
    command.upgrade(config, "head")
