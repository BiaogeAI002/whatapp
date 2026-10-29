"""F21.03-B2 privacy erase status API."""

import uuid

import pyotp

from app.workers.privacy_erase_worker import run_once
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
    if response.status_code == 202:
        verified = client.post(
            "/api/v1/auth/mfa/verify",
            json={
                "challenge_id": response.json()["data"]["challenge_id"],
                "code": pyotp.TOTP(actor["secret"]).now(),
            },
            headers=ORIGIN,
        )
        assert verified.status_code == 200, verified.text
    else:
        assert response.status_code == 200, response.text
    return client.get("/api/v1/auth/csrf").json()["data"]["token"]


def _create_and_approve(
    client,
    setup,
    *,
    action: str = "erase",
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
            "Idempotency-Key": f"privacy-erase-api-{uuid.uuid4()}",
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


def test_erase_status_tracks_pending_and_succeeded_job(
    client,
    privacy_setup,
    tmp_path,
):
    approved = _create_and_approve(client, privacy_setup)
    pending = client.get(
        f"/api/v1/privacy-requests/{approved['request']['id']}/erase",
        headers=ORIGIN,
    )
    assert pending.status_code == 200, pending.text
    pending_data = pending.json()["data"]
    assert pending_data["status"] == "pending"
    assert pending_data["counts"] == {}
    assert pending_data["files_deleted"] == 0
    assert pending_data["completed_at"] is None
    assert "WhatsApp" in pending_data["remote_copy_notice"]

    client.app.state.settings.files_private_dir = str(tmp_path / "private")
    assert run_once(settings=client.app.state.settings) is True
    completed = client.get(
        f"/api/v1/privacy-requests/{approved['request']['id']}/erase",
        headers=ORIGIN,
    )
    assert completed.status_code == 200, completed.text
    data = completed.json()["data"]
    assert data["status"] == "succeeded"
    assert data["counts"]["messages"] == 0
    assert data["counts"]["files"] == 0
    assert data["files_deleted"] == 0
    assert data["completed_at"] is not None
    assert data["error_code"] is None
    assert set(data) == {
        "request_id",
        "status",
        "counts",
        "files_deleted",
        "completed_at",
        "error_code",
        "remote_copy_notice",
    }


def test_erase_status_rejects_wrong_action_and_permissions(
    client,
    privacy_setup,
):
    approved_export = _create_and_approve(
        client,
        privacy_setup,
        action="export",
    )
    wrong_action = client.get(
        f"/api/v1/privacy-requests/{approved_export['request']['id']}/erase",
        headers=ORIGIN,
    )
    assert wrong_action.status_code == 409
    assert wrong_action.json()["error"]["code"] == "STATE_CONFLICT"

    _login(client, privacy_setup["reader"])
    denied = client.get(
        f"/api/v1/privacy-requests/{approved_export['request']['id']}/erase",
        headers=ORIGIN,
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    _login(client, privacy_setup["other"])
    foreign = client.get(
        f"/api/v1/privacy-requests/{approved_export['request']['id']}/erase",
        headers=ORIGIN,
    )
    assert foreign.status_code == 404
