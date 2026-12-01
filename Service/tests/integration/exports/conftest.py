"""Isolated MySQL fixture for F20.01-B/F10.01-C migration tests."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from tests.integration.campaigns.conftest import make_campaign_setup  # noqa: F401
from tests.integration.contact_imports.conftest import import_setup  # noqa: F401
from tests.integration.contacts.conftest import contact_setup  # noqa: F401


@pytest.fixture(scope="module")
def isolated_export_migration_engine():
    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_f1001c_rev23_{uuid.uuid4().hex[:12]}_test"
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
            connection.exec_driver_sql(
                f"DROP DATABASE IF EXISTS `{database_name}`"
            )
        server_engine.dispose()


@pytest.fixture()
def import_with_errors(client, request):
    contact_import_setup = request.getfixturevalue("import_setup")
    admin = contact_import_setup["switch"]("admin")
    response = client.post(
        "/api/v1/contact-imports/manual",
        json={
            "rows": [
                {
                    "phone": "13900009901",
                    "display_name": "=SUM(1,1)",
                    "variables": {"first_name": "Alice"},
                },
                {
                    "phone": "13900009901",
                    "display_name": "Alice B",
                    "variables": {"first_name": "Alicia"},
                },
                {
                    "phone": "13900009902",
                    "display_name": "Valid Contact",
                    "variables": {"first_name": "Valid"},
                },
                {
                    "phone": "bad",
                    "display_name": "Bad phone",
                    "variables": {"first_name": "Error"},
                },
            ],
            "default_region": "CN",
        },
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": admin["csrf"],
            "Idempotency-Key": "f1001c-export-fixture",
        },
    )
    assert response.status_code == 202, response.text
    import_id = response.json()["data"]["resource"]["id"]

    from app.workers.contact_import_worker import run_once as run_import_once

    assert run_import_once(settings=client.app.state.settings) is True
    detail = client.get(
        f"/api/v1/contact-imports/{import_id}",
        headers={"Origin": "http://testserver"},
    ).json()["data"]
    assert detail["status"] == "ready"
    assert detail["counts"]["error"] == 1
    assert detail["counts"]["conflict"] == 1
    return {
        **detail,
        "actor": admin,
        "setup": contact_import_setup,
    }


@pytest.fixture()
def completed_export(client, import_with_errors):
    from app.workers.export_worker import run_once as run_export_once

    actor = import_with_errors["setup"]["switch"]("admin")
    response = client.post(
        "/api/v1/exports",
        json={
            "dataset": "import_errors",
            "filters": {"import_id": import_with_errors["id"]},
            "fields": [
                "row_number",
                "disposition",
                "error_codes",
                "phone_masked",
                "display_name",
                "variables",
            ],
        },
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": "f1001c-ticket-export",
        },
    )
    assert response.status_code == 202, response.text
    export_id = response.json()["data"]["resource"]["id"]
    assert run_export_once(settings=client.app.state.settings) is True
    detail = client.get(
        f"/api/v1/exports/{export_id}",
        headers={"Origin": "http://testserver"},
    ).json()["data"]
    assert detail["status"] == "succeeded"
    return {
        **detail,
        "actor": actor,
        "import": import_with_errors,
        "setup": import_with_errors["setup"],
    }


def _completed_contact_export(
    client,
    contact_fixture,
    *,
    include_full_phone: bool,
):
    from app.workers.export_worker import run_once as run_export_once

    admin = contact_fixture["switch"](contact_fixture["actors"]["admin"])
    contact_response = client.post(
        "/api/v1/contacts",
        json={
            "phone": "13900010201",
            "default_region": "CN",
            "display_name": "Export Contact",
            "source": "manual",
            "tags": ["vip"],
        },
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": admin["csrf"],
        },
    )
    assert contact_response.status_code == 201, contact_response.text

    actor = (
        admin
        if include_full_phone
        else contact_fixture["switch"](contact_fixture["actors"]["masked"])
    )
    response = client.post(
        "/api/v1/exports",
        json={
            "dataset": "contacts",
            "filters": {"tag": "vip"},
            "include_full_phone": include_full_phone,
        },
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": (
                "f1003-contact-ticket-full"
                if include_full_phone
                else "f1003-contact-ticket-masked"
            ),
        },
    )
    assert response.status_code == 202, response.text
    export_id = response.json()["data"]["resource"]["id"]
    assert run_export_once(settings=client.app.state.settings) is True
    detail = client.get(
        f"/api/v1/exports/{export_id}",
        headers={"Origin": "http://testserver"},
    ).json()["data"]
    assert detail["status"] == "succeeded"
    return {
        **detail,
        "actor": actor,
        "setup": contact_fixture,
    }


@pytest.fixture()
def completed_masked_contact_export(client, request):
    return _completed_contact_export(
        client,
        request.getfixturevalue("contact_setup"),
        include_full_phone=False,
    )


@pytest.fixture()
def completed_full_contact_export(client, request):
    return _completed_contact_export(
        client,
        request.getfixturevalue("contact_setup"),
        include_full_phone=True,
    )
