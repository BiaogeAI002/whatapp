"""F21.03-B1 privacy export status and restricted download API."""

import uuid

import pyotp

from app.workers.privacy_worker import run_once
from tests.integration.privacy.conftest import PASSWORD

ORIGIN = {"Origin": "http://testserver"}


def _login(client, actor) -> str:
    client.cookies.clear()
    response = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": actor["tenant"]["code"],
            "username": actor["login_name"],
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    assert response.status_code == 202, response.text
    verified = client.post(
        "/api/v1/auth/mfa/verify",
        json={
            "challenge_id": response.json()["data"]["challenge_id"],
            "code": pyotp.TOTP(actor["secret"]).now(),
        },
        headers=ORIGIN,
    )
    assert verified.status_code == 200, verified.text
    return client.get("/api/v1/auth/csrf").json()["data"]["token"]


def _create_and_approve(
    client,
    setup,
    *,
    action: str = "export",
) -> dict:
    requester_csrf = _login(client, setup["requester"])
    created = client.post(
        "/api/v1/privacy-requests",
        json={
            "subject_type": "contact",
            "subject_id": setup["contact_id"],
            "action": action,
            "reason": f"synthetic privacy {action} API",
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": requester_csrf,
            "Idempotency-Key": f"privacy-export-api-{uuid.uuid4()}",
        },
    )
    assert created.status_code == 201, created.text
    request = created.json()["data"]
    approver_csrf = _login(client, setup["approver"])
    approved = client.post(
        f"/api/v1/privacy-requests/{request['id']}/approve",
        headers={
            **ORIGIN,
            "X-CSRF-Token": approver_csrf,
            "If-Match": '"1"',
        },
    )
    assert approved.status_code == 202, approved.text
    return approved.json()["data"]


def _completed_export(client, setup, tmp_path) -> dict:
    approved = _create_and_approve(client, setup)
    client.app.state.settings.files_private_dir = str(tmp_path / "private")
    assert run_once(settings=client.app.state.settings) is True
    requester_csrf = _login(client, setup["requester"])
    status = client.get(
        f"/api/v1/privacy-requests/{approved['request']['id']}/export",
        headers=ORIGIN,
    )
    assert status.status_code == 200, status.text
    return {
        **approved,
        "export": status.json()["data"],
        "requester_csrf": requester_csrf,
    }


def test_export_status_tracks_job_and_requester_can_download(
    client,
    privacy_setup,
    tmp_path,
):
    approved = _create_and_approve(client, privacy_setup)
    pending = client.get(
        f"/api/v1/privacy-requests/{approved['request']['id']}/export",
        headers=ORIGIN,
    )
    assert pending.status_code == 200
    assert pending.json()["data"]["status"] == "pending"
    assert pending.json()["data"]["download_available"] is False

    client.app.state.settings.files_private_dir = str(tmp_path / "private")
    assert run_once(settings=client.app.state.settings) is True
    requester_csrf = _login(client, privacy_setup["requester"])
    completed = client.get(
        f"/api/v1/privacy-requests/{approved['request']['id']}/export",
        headers=ORIGIN,
    )
    assert completed.status_code == 200, completed.text
    data = completed.json()["data"]
    assert data["status"] == "succeeded"
    assert data["download_available"] is True
    assert data["file_id"] is not None
    assert data["sha256"] is not None

    ticket = client.post(
        f"/api/v1/privacy-requests/{approved['request']['id']}/download-tickets",
        headers={**ORIGIN, "X-CSRF-Token": requester_csrf},
    )
    assert ticket.status_code == 200, ticket.text
    download = client.get(ticket.json()["data"]["ticket_url"])
    assert download.status_code == 200
    assert download.headers["cache-control"] == "private, no-store"
    assert download.json()["schema_version"] == "contact-privacy-export-v1"


def test_other_reviewer_cannot_download_and_generic_files_hide_result(
    client,
    privacy_setup,
    tmp_path,
):
    completed = _completed_export(client, privacy_setup, tmp_path)
    reviewer_csrf = _login(client, privacy_setup["reviewer"])
    visible = client.get(
        f"/api/v1/privacy-requests/{completed['request']['id']}/export",
        headers=ORIGIN,
    )
    assert visible.status_code == 200
    denied = client.post(
        f"/api/v1/privacy-requests/{completed['request']['id']}/download-tickets",
        headers={**ORIGIN, "X-CSRF-Token": reviewer_csrf},
    )
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    file_id = completed["export"]["file_id"]
    assert client.get(f"/api/v1/files/{file_id}").status_code == 404
    listed = client.get("/api/v1/files", headers=ORIGIN)
    assert listed.status_code == 200
    assert all(row["id"] != file_id for row in listed.json()["data"])

    cross_tenant = _login(client, privacy_setup["other"])
    assert client.get(
        f"/api/v1/privacy-requests/{completed['request']['id']}/export",
        headers=ORIGIN,
    ).status_code == 404
    denied_cross = client.post(
        f"/api/v1/privacy-requests/{completed['request']['id']}/download-tickets",
        headers={**ORIGIN, "X-CSRF-Token": cross_tenant},
    )
    assert denied_cross.status_code == 404


def test_ticket_is_bound_to_original_approver_session(
    client,
    privacy_setup,
    tmp_path,
):
    completed = _completed_export(client, privacy_setup, tmp_path)
    approver_csrf = _login(client, privacy_setup["approver"])
    ticket = client.post(
        f"/api/v1/privacy-requests/{completed['request']['id']}/download-tickets",
        headers={**ORIGIN, "X-CSRF-Token": approver_csrf},
    )
    assert ticket.status_code == 200, ticket.text
    ticket_url = ticket.json()["data"]["ticket_url"]

    _login(client, privacy_setup["approver"])
    reused = client.get(ticket_url)
    assert reused.status_code == 403
    assert reused.json()["error"]["code"] == "DOWNLOAD_SUBJECT_MISMATCH"


def test_erase_request_has_no_export_surface(client, privacy_setup):
    approved = _create_and_approve(client, privacy_setup, action="erase")
    requester_csrf = _login(client, privacy_setup["requester"])
    status = client.get(
        f"/api/v1/privacy-requests/{approved['request']['id']}/export",
        headers=ORIGIN,
    )
    assert status.status_code == 409
    ticket = client.post(
        f"/api/v1/privacy-requests/{approved['request']['id']}/download-tickets",
        headers={**ORIGIN, "X-CSRF-Token": requester_csrf},
    )
    assert ticket.status_code == 409
