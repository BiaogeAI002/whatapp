"""F19.01-A branding settings API behavior."""

from tests.integration.settings.conftest import ORIGIN


def _headers(actor: dict, **extra: str) -> dict[str, str]:
    return {
        **ORIGIN,
        "X-CSRF-Token": actor["csrf"],
        **extra,
    }


def _create(actor, client, key: str, value: str, version: int, key_id: str):
    return client.put(
        f"/api/v1/settings/branding/{key}",
        json={"value": value},
        headers=_headers(
            actor,
            **{
                "If-Match": f'"{version}"',
                "Idempotency-Key": key_id,
            },
        ),
    )


def _validate(actor, client, candidate: int, key_id: str):
    return client.post(
        "/api/v1/settings/branding/validate",
        json={"candidate_version": candidate},
        headers=_headers(actor, **{"Idempotency-Key": key_id}),
    )


def _activate(actor, client, candidate: int, version: int):
    return client.post(
        "/api/v1/settings/branding/activate",
        json={"candidate_version": candidate},
        headers=_headers(actor, **{"If-Match": f'"{version}"'}),
    )


def test_default_branding_and_permissions(
    client,
    db_engine,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    response = client.get("/api/v1/settings/branding")
    assert response.status_code == 200
    assert response.headers["etag"] == '"1"'
    assert response.json()["data"] == {
        "namespace": "branding",
        "active_revision": 1,
        "version": 1,
        "entries": [
            {"key": "system_name", "value": "品牌租户"},
            {"key": "description", "value": "品牌描述"},
            {"key": "footer_text", "value": ""},
            {"key": "footer_link", "value": ""},
            {"key": "copyright", "value": ""},
            {"key": "filing_number", "value": ""},
        ],
    }

    reader = switch_settings_actor(settings_setup["reader"])
    assert client.get("/api/v1/settings/branding").status_code == 200
    assert (
        _create(reader, client, "footer_text", "只读", 1, "reader-key-000001")
        .status_code
        == 403
    )

    switch_settings_actor(settings_setup["denied"])
    assert client.get("/api/v1/settings/branding").status_code == 403

    switch_settings_actor(writer)
    missing = client.put(
        "/api/v1/settings/branding/footer_text",
        json={"value": "x"},
        headers=_headers(
            writer,
            **{"If-Match": '"1"', "Idempotency-Key": "missing-csrf-0001"},
        ),
    )
    assert missing.status_code == 403


def test_candidate_create_is_idempotent_and_does_not_change_active(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    first = _create(
        writer,
        client,
        "footer_text",
        "  页脚  ",
        1,
        "candidate-key-00001",
    )
    assert first.status_code == 201, first.text
    assert first.json()["data"] == {
        "candidate_version": 2,
        "base_version": 1,
        "validation": "pending",
    }
    replay = _create(
        writer,
        client,
        "footer_text",
        "页脚",
        1,
        "candidate-key-00001",
    )
    assert replay.status_code == 200
    assert replay.json()["data"] == first.json()["data"]
    active = client.get("/api/v1/settings/branding").json()["data"]
    assert active["version"] == 1
    assert next(
        item["value"] for item in active["entries"] if item["key"] == "footer_text"
    ) == ""
    revision = client.get("/api/v1/settings/branding/revisions/2").json()["data"]
    assert revision["values"]["footer_text"] == "页脚"
    assert revision["values"]["system_name"] == "品牌租户"
    assert revision["validation"] == "pending"


def test_validation_job_replay_and_failed_candidate_cannot_activate(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    failed_candidate = _create(
        writer,
        client,
        "system_name",
        " ",
        1,
        "invalid-candidate-01",
    ).json()["data"]["candidate_version"]
    validated = _validate(writer, client, failed_candidate, "validate-key-00001")
    assert validated.status_code == 202, validated.text
    job = validated.json()["data"]
    assert job["kind"] == "settings_validate"
    assert job["status"] == "succeeded"
    assert job["resource"]["type"] == "setting_revision"
    assert job["resource"]["url"] is None
    replay = _validate(writer, client, failed_candidate, "validate-key-00002")
    assert replay.status_code == 202
    assert replay.json()["data"]["id"] == job["id"]
    revision = client.get(
        f"/api/v1/settings/branding/revisions/{failed_candidate}"
    ).json()["data"]
    assert revision["validation"] == "failed"
    assert revision["validation_errors"] == [
        {"field": "system_name", "reason": "系统名称不能为空"}
    ]
    denied = _activate(writer, client, failed_candidate, 1)
    assert denied.status_code == 409


def test_write_preconditions_and_unsafe_footer_link(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    missing_match = client.put(
        "/api/v1/settings/branding/footer_link",
        json={"value": "https://example.test"},
        headers=_headers(
            writer,
            **{"Idempotency-Key": "precondition-key-01"},
        ),
    )
    assert missing_match.status_code == 428
    missing_idempotency = client.put(
        "/api/v1/settings/branding/footer_link",
        json={"value": "https://example.test"},
        headers=_headers(writer, **{"If-Match": '"1"'}),
    )
    assert missing_idempotency.status_code == 400

    candidate = _create(
        writer,
        client,
        "footer_link",
        "javascript:alert(1)",
        1,
        "unsafe-footer-key-01",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, candidate, "unsafe-footer-val-01")
    revision = client.get(
        f"/api/v1/settings/branding/revisions/{candidate}"
    ).json()["data"]
    assert revision["validation"] == "failed"
    assert revision["validation_errors"] == [
        {
            "field": "footer_link",
            "reason": "必须是安全的 http 或 https URL",
        }
    ]


def test_activation_cas_and_stale_candidate(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    first = _create(
        writer,
        client,
        "footer_text",
        "第一",
        1,
        "activation-key-0001",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, first, "activation-val-0001")
    activated = _activate(writer, client, first, 1)
    assert activated.status_code == 200, activated.text
    assert activated.headers["etag"] == '"2"'
    assert activated.json()["data"]["active_revision"] == first

    second = _create(
        writer,
        client,
        "footer_text",
        "第二",
        2,
        "activation-key-0002",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, second, "activation-val-0002")
    stale = _activate(writer, client, second, 1)
    assert stale.status_code == 409
    current = _activate(writer, client, second, 2)
    assert current.status_code == 200
    stale_again = _activate(writer, client, first, 2)
    assert stale_again.status_code == 409


def test_defaults_rollback_revision_list_and_tenant_isolation(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    revision = _create(
        writer,
        client,
        "copyright",
        "ACME",
        1,
        "rollback-key-000001",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, revision, "rollback-val-000001")
    _activate(writer, client, revision, 1)
    latest = _create(
        writer,
        client,
        "copyright",
        "ACME 2026",
        2,
        "rollback-key-000001b",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, latest, "rollback-val-000002")
    _activate(writer, client, latest, 2)

    defaults = client.post(
        "/api/v1/settings/branding/defaults",
        headers=_headers(
            writer,
            **{
                "If-Match": '"3"',
                "Idempotency-Key": "defaults-key-00001",
            },
        ),
    )
    assert defaults.status_code == 201, defaults.text
    defaults_version = defaults.json()["data"]["candidate_version"]
    _validate(writer, client, defaults_version, "defaults-val-00001")

    rollback = client.post(
        "/api/v1/settings/branding/rollback",
        json={"target_version": revision},
        headers=_headers(
            writer,
            **{
                "If-Match": '"3"',
                "Idempotency-Key": "rollback-key-000002",
            },
        ),
    )
    assert rollback.status_code == 201, rollback.text
    assert rollback.json()["data"]["validation"] == "pending"

    listed = client.get("/api/v1/settings/branding/revisions?limit=3")
    assert listed.status_code == 200
    rows = listed.json()["data"]
    assert len(rows) == 3
    assert "values" not in rows[0]
    assert listed.json()["page"]["next_cursor"] is not None
    tail = client.get(
        "/api/v1/settings/branding/revisions",
        params={
            "limit": 3,
            "cursor": listed.json()["page"]["next_cursor"],
        },
    )
    assert tail.status_code == 200
    assert len(tail.json()["data"]) == 2

    switch_settings_actor(settings_setup["other_writer"])
    other_active = client.get("/api/v1/settings/branding").json()["data"]
    assert other_active["entries"][0]["value"] == "其他租户"
    assert other_active["active_revision"] == 1
