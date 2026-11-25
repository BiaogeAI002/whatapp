"""F06.02B message attachment DTO and same-session download."""

from tests.integration.files.conftest import ORIGIN


def test_message_view_exposes_safe_attachment_metadata_and_ticket(
    client,
    inbound_media_ready,
):
    setup = inbound_media_ready
    history = client.get(
        f"/api/v1/conversations/{setup['conversation_id']}/messages"
    )
    assert history.status_code == 200, history.text
    message = history.json()["data"][0]
    assert message["attachment"] == {
        "status": "ready",
        "media_type": "image",
        "filename": "photo.png",
        "mime": "image/png",
        "size_bytes": len(setup["content"]),
        "downloadable": True,
        "error_code": None,
    }
    assert "storage_key" not in history.text
    assert "sha256" not in history.text

    issued = client.post(
        f"/api/v1/messages/{setup['message_id']}/attachment-tickets",
        headers={**ORIGIN, "X-CSRF-Token": setup["csrf"]},
    )
    assert issued.status_code == 200, issued.text
    assert issued.headers["cache-control"] == "no-store"
    ticket_url = issued.json()["data"]["ticket_url"]
    downloaded = client.get(ticket_url)
    assert downloaded.status_code == 200
    assert downloaded.content == setup["content"]
    assert downloaded.headers["content-disposition"].startswith("inline")


def test_attachment_ticket_is_same_session_and_requires_messages_read(
    client,
    inbound_media_ready,
):
    setup = inbound_media_ready
    issued = client.post(
        f"/api/v1/messages/{setup['message_id']}/attachment-tickets",
        headers={**ORIGIN, "X-CSRF-Token": setup["csrf"]},
    )
    assert issued.status_code == 200, issued.text
    ticket_url = issued.json()["data"]["ticket_url"]

    setup["switch_second_member"]()
    mismatch = client.get(ticket_url)
    assert mismatch.status_code == 403
    assert mismatch.json()["error"]["code"] == "DOWNLOAD_SUBJECT_MISMATCH"


def test_attachment_ticket_hides_other_tenant_resource(
    client,
    inbound_media_ready,
):
    setup = inbound_media_ready
    issued = client.post(
        f"/api/v1/messages/{setup['message_id']}/attachment-tickets",
        headers={**ORIGIN, "X-CSRF-Token": setup["csrf"]},
    )
    ticket_url = issued.json()["data"]["ticket_url"]

    setup["switch_other_tenant"]()
    hidden = client.get(ticket_url)
    assert hidden.status_code == 404
