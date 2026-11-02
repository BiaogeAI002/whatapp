"""F21.03-B2 privacy erase receipt schema and migration contract."""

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

from app.modules.privacy.models import PrivacyEraseFile, PrivacyEraseReceipt
from app.modules.privacy.schemas import PrivacyEraseView


@pytest.fixture(scope="module")
def isolated_rev35_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2103b2_rev35_{uuid.uuid4().hex[:12]}_test"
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


def test_rev35_models_and_dto_freeze_erase_evidence_fields():
    assert PrivacyEraseReceipt.__tablename__ == "privacy_erase_receipts"
    assert PrivacyEraseFile.__tablename__ == "privacy_erase_files"
    for field in (
        "request_id",
        "job_id",
        "contact_id",
        "phase",
        "counts",
        "files_total",
        "files_deleted",
        "evidence_sha256",
        "completed_at",
        "error_code",
    ):
        assert field in PrivacyEraseReceipt.__table__.columns
    for field in ("receipt_id", "file_id", "reason", "status", "attempt", "error_code"):
        assert field in PrivacyEraseFile.__table__.columns
    for field in (
        "request_id",
        "status",
        "counts",
        "files_deleted",
        "completed_at",
        "error_code",
        "remote_copy_notice",
    ):
        assert field in PrivacyEraseView.model_fields


def test_rev35_creates_receipt_file_tasks_and_roundtrips(
    isolated_rev35_engine,
):
    engine, config = isolated_rev35_engine
    inspector = inspect(engine)
    assert {"privacy_erase_receipts", "privacy_erase_files"} <= set(
        inspector.get_table_names()
    )
    receipt_columns = {
        column["name"]: column
        for column in inspector.get_columns("privacy_erase_receipts")
    }
    assert receipt_columns["counts"]["nullable"] is False
    assert receipt_columns["completed_at"]["nullable"] is True

    with engine.connect() as connection:
        checks = set(
            connection.execute(
                text(
                    "SELECT CONSTRAINT_NAME FROM information_schema.TABLE_CONSTRAINTS "
                    "WHERE CONSTRAINT_SCHEMA=DATABASE() "
                    "AND CONSTRAINT_TYPE='CHECK' "
                    "AND TABLE_NAME IN "
                    "('privacy_erase_receipts','privacy_erase_files')"
                )
            ).scalars()
        )
    assert {
        "chk_privacy_erase_receipts_phase",
        "chk_privacy_erase_receipts_file_counts",
        "chk_privacy_erase_files_reason",
        "chk_privacy_erase_files_status",
        "chk_privacy_erase_files_attempts",
    } <= checks

    command.downgrade(config, "d9e4f1a2b603")
    downgraded = inspect(engine)
    assert "privacy_erase_receipts" not in downgraded.get_table_names()
    assert "privacy_erase_files" not in downgraded.get_table_names()

    command.upgrade(config, "head")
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


def test_rev35_refuses_downgrade_after_succeeded_receipt(
    isolated_rev35_engine,
):
    engine, config = isolated_rev35_engine
    tenant_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    member_id = str(uuid.uuid4())
    contact_id = str(uuid.uuid4())
    request_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    receipt_id = str(uuid.uuid4())
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO tenants "
                "(id,created_at,updated_at,version,code,name,description,status,"
                "timezone,expires_at) VALUES "
                "(UNHEX(REPLACE(:tenant,'-','')),UTC_TIMESTAMP(6),"
                "UTC_TIMESTAMP(6),1,'rev35-downgrade','Downgrade',NULL,'active',"
                "'Pacific/Honolulu',NULL)"
            ),
            {"tenant": tenant_id},
        )
        connection.execute(
            text(
                "INSERT INTO users "
                "(id,created_at,updated_at,version,email_normalized,"
                "password_hash,mfa_secret_ref,disabled) VALUES "
                "(UNHEX(REPLACE(:user,'-','')),UTC_TIMESTAMP(6),"
                "UTC_TIMESTAMP(6),1,'rev35-downgrade@example.invalid','hash',"
                "NULL,0)"
            ),
            {"user": user_id},
        )
        connection.execute(
            text(
                "INSERT INTO memberships "
                "(id,created_at,updated_at,version,tenant_id,user_id,"
                "login_name,organization_id,display_name,status,authz_version,"
                "contact_phone_ciphertext) VALUES "
                "(UNHEX(REPLACE(:member,'-','')),UTC_TIMESTAMP(6),"
                "UTC_TIMESTAMP(6),1,UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:user,'-','')),'rev35-member',NULL,"
                "'Rev35 Member','active',1,NULL)"
            ),
            {"member": member_id, "tenant": tenant_id, "user": user_id},
        )
        connection.execute(
            text(
                "INSERT INTO contacts "
                "(id,created_at,updated_at,version,tenant_id,phone_e164,"
                "display_name,tags,source,suppressed,erased_at) VALUES "
                "(UNHEX(REPLACE(:contact,'-','')),UTC_TIMESTAMP(6),"
                "UTC_TIMESTAMP(6),1,UNHEX(REPLACE(:tenant,'-','')),"
                "'+8613800138000','Erase Subject',JSON_ARRAY(),'manual',0,NULL)"
            ),
            {"contact": contact_id, "tenant": tenant_id},
        )
        connection.execute(
            text(
                "INSERT INTO job_runs "
                "(id,created_at,updated_at,version,tenant_id,kind,resource_type,"
                "resource_id,initiator_type,initiator_id,"
                "expected_resource_version,result_resource_type,"
                "result_resource_id,processed,succeeded,failed,status,attempt,"
                "lease_until,retry_of_job_id,cancel_requested_at,"
                "cancel_requested_by,lease_generation,next_retry_at,error_code) "
                "VALUES "
                "(UNHEX(REPLACE(:job,'-','')),UTC_TIMESTAMP(6),"
                "UTC_TIMESTAMP(6),1,UNHEX(REPLACE(:tenant,'-','')),"
                "'privacy_erase','privacy_request',"
                "UNHEX(REPLACE(:request,'-','')),'member',"
                "UNHEX(REPLACE(:member,'-','')),1,NULL,NULL,0,0,0,'pending',"
                "0,NULL,NULL,NULL,NULL,0,NULL,NULL)"
            ),
            {
                "job": job_id,
                "tenant": tenant_id,
                "request": request_id,
                "member": member_id,
            },
        )
        connection.execute(
            text(
                "INSERT INTO privacy_requests "
                "(id,created_at,updated_at,version,tenant_id,subject_type,"
                "subject_id,action,reason,decision,requested_by,job_id,"
                "decided_by,decided_at,decision_reason) VALUES "
                "(UNHEX(REPLACE(:request,'-','')),UTC_TIMESTAMP(6),"
                "UTC_TIMESTAMP(6),2,UNHEX(REPLACE(:tenant,'-','')),'contact',"
                "UNHEX(REPLACE(:contact,'-','')),'erase','approved erase',"
                "'approved',UNHEX(REPLACE(:member,'-','')),"
                "UNHEX(REPLACE(:job,'-','')),UNHEX(REPLACE(:member,'-','')),"
                "UTC_TIMESTAMP(6),NULL)"
            ),
            {
                "request": request_id,
                "tenant": tenant_id,
                "contact": contact_id,
                "member": member_id,
                "job": job_id,
            },
        )
        connection.execute(
            text(
                "INSERT INTO privacy_erase_receipts "
                "(tenant_id,id,created_at,updated_at,version,request_id,job_id,"
                "contact_id,phase,counts,files_total,files_deleted,"
                "evidence_sha256,completed_at,error_code) VALUES "
                "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:receipt,'-','')),"
                "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
                "UNHEX(REPLACE(:request,'-','')),UNHEX(REPLACE(:job,'-','')),"
                "UNHEX(REPLACE(:contact,'-','')),'succeeded',JSON_OBJECT(),0,0,"
                ":sha256,UTC_TIMESTAMP(6),NULL)"
            ),
            {
                "tenant": tenant_id,
                "receipt": receipt_id,
                "request": request_id,
                "job": job_id,
                "contact": contact_id,
                "sha256": "a" * 64,
            },
        )

    with pytest.raises(RuntimeError, match="擦除证据"):
        command.downgrade(config, "d9e4f1a2b603")

    with engine.connect() as connection:
        assert (
            connection.execute(
                text(
                    "SELECT phase FROM privacy_erase_receipts "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id=UNHEX(REPLACE(:receipt,'-',''))"
                ),
                {"tenant": tenant_id, "receipt": receipt_id},
            ).scalar_one()
            == "succeeded"
        )
