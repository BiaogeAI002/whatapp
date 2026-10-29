"""F21.03-B1 privacy export dataset migration contract."""

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev34_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f2103b1_rev34_{uuid.uuid4().hex[:12]}_test"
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


def test_rev34_expands_export_dataset_and_roundtrips(isolated_rev34_engine):
    engine, config = isolated_rev34_engine
    with engine.connect() as connection:
        definition = connection.execute(
            text(
                "SELECT CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS "
                "WHERE CONSTRAINT_SCHEMA=DATABASE() "
                "AND CONSTRAINT_NAME='chk_export_jobs_dataset'"
            )
        ).scalar_one()
    assert "privacy_contact" in definition

    command.downgrade(config, "c8d3e0f2a501")
    with engine.connect() as connection:
        downgraded = connection.execute(
            text(
                "SELECT CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS "
                "WHERE CONSTRAINT_SCHEMA=DATABASE() "
                "AND CONSTRAINT_NAME='chk_export_jobs_dataset'"
            )
        ).scalar_one()
    assert "privacy_contact" not in downgraded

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


def test_rev34_backfills_existing_approved_privacy_export(
    isolated_rev34_engine,
):
    engine, config = isolated_rev34_engine
    command.downgrade(config, "c8d3e0f2a501")
    tenant_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    member_id = str(uuid.uuid4())
    request_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    subject_id = str(uuid.uuid4())
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO tenants "
                "(id,created_at,updated_at,version,code,name,description,status,"
                "timezone,expires_at) VALUES "
                "(UNHEX(REPLACE(:tenant,'-','')),UTC_TIMESTAMP(6),"
                "UTC_TIMESTAMP(6),1,'rev34-backfill','Backfill',NULL,'active',"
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
                "UTC_TIMESTAMP(6),1,'rev34-backfill@example.invalid','hash',"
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
                "UNHEX(REPLACE(:user,'-','')),'rev34-member',NULL,"
                "'Rev34 Member','active',1,NULL)"
            ),
            {"member": member_id, "tenant": tenant_id, "user": user_id},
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
                "'privacy_export','privacy_request',"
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
                "UNHEX(REPLACE(:subject,'-','')),'export','approved backfill',"
                "'approved',UNHEX(REPLACE(:member,'-','')),"
                "UNHEX(REPLACE(:job,'-','')),UNHEX(REPLACE(:member,'-','')),"
                "UTC_TIMESTAMP(6),NULL)"
            ),
            {
                "request": request_id,
                "tenant": tenant_id,
                "subject": subject_id,
                "member": member_id,
                "job": job_id,
            },
        )

    command.upgrade(config, "head")
    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT dataset,JSON_UNQUOTE(JSON_EXTRACT(filters,"
                "'$.subject_id')) FROM export_jobs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND job_id=UNHEX(REPLACE(:job,'-',''))"
            ),
            {"tenant": tenant_id, "job": job_id},
        ).one()
    assert tuple(row) == ("privacy_contact", subject_id)
