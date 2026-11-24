"""F06.02B attachment Files stay outside generic F20 APIs."""

import uuid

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
