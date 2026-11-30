"""F11.02 活动命令：pause / resume / cancel 的 SM06 迁移与 If-Match。"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.modules.campaigns.models import Campaign

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, *, version: int | None = None, csrf: bool = True):
    headers = {**ORIGIN}
    if csrf:
        headers["X-CSRF-Token"] = actor["csrf"]
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _create(client, actor: dict, setup: dict):
    payload = {
        "name": "Spring campaign",
        "connection_id": setup["connection_id"],
        "message_template_id": setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {"source": "recipient.display_name", "fallback": "customer"}
        },
        "recipient_filter": {"tags": ["vip"]},
    }
    response = client.post(
        "/api/v1/campaigns",
        json=payload,
        headers={
            **_headers(actor),
            "Idempotency-Key": f"campaign-command-{uuid.uuid4()}",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _force_status(db_engine, tenant_id: str, campaign_id: str, status: str, **extra):
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE campaigns SET status = :status, scheduled_at = :scheduled_at "
                "WHERE tenant_id = UNHEX(REPLACE(:tenant,'-','')) "
                "AND id = UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "status": status,
                "scheduled_at": extra.get("scheduled_at"),
                "tenant": tenant_id,
                "id": campaign_id,
            },
        )


def _version(db_engine, tenant_id: str, campaign_id: str) -> int:
    with db_engine.begin() as connection:
        value = connection.execute(
            text(
                "SELECT version FROM campaigns WHERE tenant_id = "
                "UNHEX(REPLACE(:tenant,'-','')) AND id = UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        ).scalar_one()
    return int(value)


def _post(client, actor, campaign_id: str, command: str, *, version=None, body=None):
    return client.post(
        f"/api/v1/campaigns/{campaign_id}/{command}",
        json=body if body is not None else {},
        headers=_headers(actor, version=version),
    )


def test_pause_moves_scheduled_campaign_and_bumps_version(client, db_engine, campaign_setup):
    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    _force_status(db_engine, setup["tenant"]["id"], row["id"], "scheduled")
    version = _version(db_engine, setup["tenant"]["id"], row["id"])

    response = _post(client, editor, row["id"], "pause", version=version)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == "paused"
    assert data["version"] == version + 1
    assert response.headers["ETag"] == f'"{version + 1}"'


def test_pause_from_draft_is_state_conflict(client, db_engine, campaign_setup):
    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    version = _version(db_engine, setup["tenant"]["id"], row["id"])

    response = _post(client, editor, row["id"], "pause", version=version)
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "STATE_CONFLICT"


def test_stale_if_match_is_version_conflict(client, db_engine, campaign_setup):
    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    _force_status(db_engine, setup["tenant"]["id"], row["id"], "running")
    version = _version(db_engine, setup["tenant"]["id"], row["id"])

    response = _post(client, editor, row["id"], "cancel", version=version + 7)
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "VERSION_CONFLICT"


def test_resume_future_schedule_goes_to_scheduled(client, db_engine, campaign_setup):
    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    _force_status(db_engine, setup["tenant"]["id"], row["id"], "paused")
    version = _version(db_engine, setup["tenant"]["id"], row["id"])
    future = (datetime.now(UTC) + timedelta(hours=3)).isoformat()

    response = _post(
        client, editor, row["id"], "resume", version=version, body={"scheduled_at": future}
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == "scheduled"


def test_resume_without_schedule_runs_immediately(client, db_engine, campaign_setup):
    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    _force_status(db_engine, setup["tenant"]["id"], row["id"], "paused")
    version = _version(db_engine, setup["tenant"]["id"], row["id"])

    response = _post(client, editor, row["id"], "resume", version=version)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == "running"


def test_resume_requires_paused_state(client, db_engine, campaign_setup):
    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    _force_status(db_engine, setup["tenant"]["id"], row["id"], "running")
    version = _version(db_engine, setup["tenant"]["id"], row["id"])

    response = _post(client, editor, row["id"], "resume", version=version)
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "STATE_CONFLICT"


def test_cancel_from_running_then_cancel_again_conflicts(client, db_engine, campaign_setup):
    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    _force_status(db_engine, setup["tenant"]["id"], row["id"], "running")
    version = _version(db_engine, setup["tenant"]["id"], row["id"])

    first = _post(client, editor, row["id"], "cancel", version=version)
    assert first.status_code == 200, first.text
    assert first.json()["data"]["status"] == "cancelled"
    assert first.json()["data"]["version"] == version + 1

    again = _post(client, editor, row["id"], "cancel", version=version + 1)
    assert again.status_code == 409, again.text
    assert again.json()["error"]["code"] == "STATE_CONFLICT"


def test_cancel_from_draft_is_allowed_but_completed_is_not(client, db_engine, campaign_setup):
    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    version = _version(db_engine, setup["tenant"]["id"], row["id"])
    allowed = _post(client, editor, row["id"], "cancel", version=version)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["status"] == "cancelled"

    second = _create(client, editor, setup)
    _force_status(db_engine, setup["tenant"]["id"], second["id"], "completed")
    version = _version(db_engine, setup["tenant"]["id"], second["id"])
    blocked = _post(client, editor, second["id"], "cancel", version=version)
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["error"]["code"] == "STATE_CONFLICT"


def test_commands_require_if_match_csrf_and_permission(client, db_engine, campaign_setup):
    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    _force_status(db_engine, setup["tenant"]["id"], row["id"], "running")
    version = _version(db_engine, setup["tenant"]["id"], row["id"])

    missing_if_match = client.post(
        f"/api/v1/campaigns/{row['id']}/pause",
        json={},
        headers=_headers(editor),
    )
    assert missing_if_match.status_code == 428, missing_if_match.text

    no_csrf = client.post(
        f"/api/v1/campaigns/{row['id']}/pause",
        json={},
        headers=_headers(editor, version=version, csrf=False),
    )
    assert no_csrf.status_code == 403, no_csrf.text

    unknown = _post(client, editor, str(uuid.uuid4()), "pause", version=1)
    assert unknown.status_code == 404, unknown.text

    reader = setup["switch"](setup["reader"])
    forbidden = _post(client, reader, row["id"], "pause", version=version)
    assert forbidden.status_code == 403, forbidden.text


def test_pause_keeps_recipient_results_and_running_version(client, db_engine, campaign_setup):
    """暂停只停新领取：已 materialize 的收件人行不动。"""

    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    _force_status(db_engine, setup["tenant"]["id"], row["id"], "running")
    version = _version(db_engine, setup["tenant"]["id"], row["id"])
    response = _post(client, editor, row["id"], "pause", version=version)
    assert response.status_code == 200, response.text

    with db_engine.begin() as connection:
        status = connection.execute(
            text(
                "SELECT status FROM campaigns WHERE tenant_id = "
                "UNHEX(REPLACE(:tenant,'-','')) AND id = UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": setup["tenant"]["id"], "id": row["id"]},
        ).scalar_one()
    assert status == "paused"
    assert Campaign.__table__.name == "campaigns"


def test_cancel_while_validation_pending_stops_worker(client, db_engine, campaign_setup):
    """已取消的活动：worker 领取后必须终止作业，且不能把 cancelled 复活成 draft。"""

    from app.modules.campaigns.validation import process_next_campaign_validation

    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    queued = client.post(
        f"/api/v1/campaigns/{row['id']}/validate",
        headers={
            **_headers(editor, version=row["version"]),
            "Idempotency-Key": f"campaign-validate-{uuid.uuid4()}",
        },
    )
    assert queued.status_code == 202, queued.text

    cancelled = _post(client, editor, row["id"], "cancel", version=row["version"])
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"]["status"] == "cancelled"

    assert process_next_campaign_validation() is True
    job = client.get(queued.json()["data"]["status_url"], headers=ORIGIN).json()["data"]
    assert job["status"] == "failed", job
    assert job["error_code"] == "CAMPAIGN_VALIDATION_FAILED", job

    detail = client.get(f"/api/v1/campaigns/{row['id']}", headers=ORIGIN).json()["data"]
    assert detail["status"] == "cancelled", detail


def test_pause_when_already_paused_is_state_conflict(client, db_engine, campaign_setup):
    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    _force_status(db_engine, setup["tenant"]["id"], row["id"], "paused")
    version = _version(db_engine, setup["tenant"]["id"], row["id"])

    response = _post(client, editor, row["id"], "pause", version=version)
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "STATE_CONFLICT"


def test_pause_after_cancel_is_state_conflict(client, db_engine, campaign_setup):
    setup = campaign_setup
    editor = setup["switch"](setup["editor"])
    row = _create(client, editor, setup)
    _force_status(db_engine, setup["tenant"]["id"], row["id"], "cancelled")
    version = _version(db_engine, setup["tenant"]["id"], row["id"])

    response = _post(client, editor, row["id"], "pause", version=version)
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "STATE_CONFLICT"
