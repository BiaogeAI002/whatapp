"""F06.02B attachment Files stay outside generic F20 APIs."""

import uuid

import pytest
from sqlalchemy import text

from tests.integration.files.conftest import ORIGIN


def test_generic_file_routes_hide_message_attachment(
    client,
    inbound_media_ready,
):
    setup = inbound_media_ready
    file_actor = setup["switch_file_admin"]()
    file_id = setup["file_id"]
    assert client.get(f"/api/v1/files/{file_id}").status_code == 404
    listed = client.get("/api/v1/files")
    assert all(row["id"] != file_id for row in listed.json()["data"])
    issued = client.post(
        f"/api/v1/files/{file_id}/download-tickets",
        headers={**ORIGIN, "X-CSRF-Token": file_actor["csrf"]},
    )
    assert issued.status_code == 404
    deleted = client.delete(
        f"/api/v1/files/{file_id}",
        headers={
            **ORIGIN,
            "X-CSRF-Token": file_actor["csrf"],
            "If-Match": '"1"',
            "Idempotency-Key": f"media-isolation-{uuid.uuid4()}",
        },
    )
    assert deleted.status_code == 404


@pytest.mark.parametrize("status", ["quarantined", "scanning", "rejected", "failed"])
def test_generic_file_ticket_hides_non_ready_attachment(
    client,
    inbound_media_ready,
    db_engine,
    status,
):
    setup = inbound_media_ready
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE files SET status=:status "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:file,'-',''))"
            ),
            {
                "status": status,
                "tenant": setup["tenant"]["id"],
                "file": setup["file_id"],
            },
        )
    file_actor = setup["switch_file_admin"]()
    issued = client.post(
        f"/api/v1/files/{setup['file_id']}/download-tickets",
        headers={**ORIGIN, "X-CSRF-Token": file_actor["csrf"]},
    )
    assert issued.status_code == 404
    assert issued.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
