"""QA 前端控制接线 × 真实后端契约（FE 发什么，后端真的收）。"""

import uuid

from sqlalchemy import text

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, version: int | None = None, *, raw: str | None = None) -> dict[str, str]:
    result = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if raw is not None:
        result["If-Match"] = raw
    elif version is not None:
        result["If-Match"] = f'"{version}"'
    return result


def _login(setup: dict) -> dict:
    return setup["switch"](setup["editor"])


def _create(client, setup: dict, actor: dict) -> dict:
    response = client.post(
        "/api/v1/campaigns",
        json={
            "name": "QA FE ctl campaign",
            "connection_id": setup["connection_id"],
            "message_template_id": setup["approved_template"],
            "locale": "zh-CN",
            "variable_bindings": {
                "first_name": {"source": "recipient.display_name", "fallback": "customer"}
            },
            "recipient_filter": {"tags": ["vip"]},
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "Idempotency-Key": f"qa-fectl-{uuid.uuid4()}",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _set_status_version(
    db_engine, setup: dict, campaign_id: str, status: str, version: int
) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE campaigns SET status=:status, version=:version "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "status": status,
                "version": version,
                "tenant": setup["tenant"]["id"],
                "id": campaign_id,
            },
        )


def _row(db_engine, setup: dict, campaign_id: str) -> tuple[str, int]:
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status, version FROM campaigns "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": setup["tenant"]["id"], "id": campaign_id},
        ).one()
    return row.status, row.version


def test_fe_adapter_shape_against_real_backend(client, db_engine, campaign_setup):
    setup = campaign_setup
    actor = _login(setup)
    campaign = _create(client, setup, actor)
    campaign_id = campaign["id"]
    _set_status_version(db_engine, setup, campaign_id, "running", 5)

    paused = client.post(
        f"/api/v1/campaigns/{campaign_id}/pause",
        headers=_headers(actor, 5),
    )
    print(
        f"PAUSE status={paused.status_code} v={paused.json().get('data', {}).get('version')} "
        f"state={paused.json().get('data', {}).get('status')}"
    )
    assert paused.status_code == 200, paused.text
    assert paused.json()["data"]["version"] == 6
    assert paused.json()["data"]["status"] == "paused"

    resumed = client.post(
        f"/api/v1/campaigns/{campaign_id}/resume",
        json={"scheduled_at": None},
        headers=_headers(actor, 6),
    )
    print(
        f"RESUME status={resumed.status_code} v={resumed.json().get('data', {}).get('version')} "
        f"state={resumed.json().get('data', {}).get('status')}"
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["data"]["version"] == 7
    assert resumed.json()["data"]["status"] == "running"

    cancelled = client.post(
        f"/api/v1/campaigns/{campaign_id}/cancel",
        headers=_headers(actor, 7),
    )
    print(
        f"CANCEL status={cancelled.status_code} "
        f"v={cancelled.json().get('data', {}).get('version')} "
        f"state={cancelled.json().get('data', {}).get('status')}"
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["data"]["version"] == 8
    assert cancelled.json()["data"]["status"] == "cancelled"
    print(f"FINAL_DB_ROW={_row(db_engine, setup, campaign_id)}")


def test_stale_missing_and_bare_if_match(client, db_engine, campaign_setup):
    setup = campaign_setup
    actor = _login(setup)
    campaign = _create(client, setup, actor)
    campaign_id = campaign["id"]
    _set_status_version(db_engine, setup, campaign_id, "running", 5)

    stale = client.post(
        f"/api/v1/campaigns/{campaign_id}/pause",
        headers=_headers(actor, 4),
    )
    print(f"STALE status={stale.status_code} code={stale.json().get('error', {}).get('code')}")
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
    assert _row(db_engine, setup, campaign_id) == ("running", 5)

    missing = client.post(f"/api/v1/campaigns/{campaign_id}/pause", headers=_headers(actor))
    print(
        f"MISSING_IF_MATCH status={missing.status_code} "
        f"code={missing.json().get('error', {}).get('code')}"
    )
    assert missing.status_code == 428
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    bare = client.post(
        f"/api/v1/campaigns/{campaign_id}/pause",
        headers=_headers(actor, raw="5"),
    )
    print(
        f"BARE_IF_MATCH status={bare.status_code} "
        f"code={bare.json().get('error', {}).get('code')}"
    )
    assert bare.status_code == 400
    assert bare.json()["error"]["code"] == "INVALID_REQUEST"

    _set_status_version(db_engine, setup, campaign_id, "cancelled", 6)
    illegal = client.post(
        f"/api/v1/campaigns/{campaign_id}/pause",
        headers=_headers(actor, 6),
    )
    print(
        f"ILLEGAL_STATE status={illegal.status_code} "
        f"code={illegal.json().get('error', {}).get('code')}"
    )
    assert illegal.status_code == 409
    assert illegal.json()["error"]["code"] == "STATE_CONFLICT"
