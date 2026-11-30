"""Fixtures for F21.02-J restore evidence tests (real MySQL, real dump/import)."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

OPERATIONS_DIR = Path(__file__).resolve().parent
PYTHON = sys.executable
MYSQL_SHIM_TEXT = f"{PYTHON} {OPERATIONS_DIR / 'mysql_cli_shim.py'}"
MYSQL_SHIM = [PYTHON, str(OPERATIONS_DIR / "mysql_cli_shim.py")]
DUMP_SHIM = [PYTHON, str(OPERATIONS_DIR / "mysqldump_shim.py")]
PASSPHRASE = "f21-02j-test-passphrase"


@pytest.fixture()
def control_url() -> str:
    url = os.environ.get("DATABASE_URL")
    assert url, "REQUIRE_MYSQL_TESTS=1 requires DATABASE_URL"
    return url


@pytest.fixture()
def unique_target(db_engine, control_url):
    name = f"be2_f2102j_{uuid.uuid4().hex[:10]}_test"
    target_url = (
        make_url(control_url)
        .set(database=name)
        .render_as_string(hide_password=False)
    )
    yield name, target_url
    with db_engine.connect() as connection:
        connection.exec_driver_sql(f"DROP DATABASE IF EXISTS `{name}`")


@pytest.fixture()
def snapshot(tmp_path, control_url, make_tenant):
    """Real encrypted backup of the migrated session DB plus one private file."""

    from app.modules.operations.backup import backup

    tenant = make_tenant()
    private = tmp_path / "source-private"
    private.mkdir()
    (private / "attachment.txt").write_text("alpha", encoding="utf-8")
    output = tmp_path / "snapshot.waenc"
    manifest = backup(
        database_url=control_url,
        private_dir=private,
        output=output,
        passphrase=PASSPHRASE,
        dump_command=DUMP_SHIM,
        source_writes_stopped=True,
    )
    return {
        "encrypted": output,
        "manifest": manifest,
        "passphrase": PASSPHRASE,
        "tenant_id": tenant["id"],
    }


@pytest.fixture()
def evidence_dir(tmp_path, monkeypatch) -> Path:
    directory = tmp_path / "evidence"
    monkeypatch.setenv("OPS_RESTORE_EVIDENCE_DIR", str(directory))
    return directory
