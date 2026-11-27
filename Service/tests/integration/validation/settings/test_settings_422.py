"""422 负向覆盖：settings 6 格 —— 请求参数校验失败（VALIDATION_FAILED）。

六格的 422 都发生在进入 handler 之前的请求校验阶段（`app/core/errors.py:122-136`）：

    GET  /settings/branding/revisions       ?limit=101     api.py:156
    GET  /settings/branding/revisions/{v}   v 非整数       api.py:184
    PUT  /settings/branding/{key}           body 缺 value  api.py:115
    POST /settings/branding/validate        body 缺 candidate_version  api.py:211
    POST /settings/branding/activate        body 缺 candidate_version  api.py:239
    POST /settings/branding/rollback        body 缺 target_version     api.py:313

权限门写在 handler 内（`settings/api.py:66-83` 的 `_context`），所以校验阶段先于
权限/CSRF/MFA/If-Match。每格带正向对照：同 op 合法输入拿到 200/201/202。
"""

from datetime import UTC, datetime

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, **extra: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": csrf, **extra}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _current_version(client) -> int:
    response = client.get("/api/v1/settings/branding", headers=ORIGIN)
    assert response.status_code == 200, response.text
    return response.json()["data"]["version"]


def _create_candidate(client, actor: dict, *, tag: str) -> dict:
    version = _current_version(client)
    created = client.put(
        "/api/v1/settings/branding/footer_text",
        json={"value": f"422 覆盖 {tag} {datetime.now(UTC).isoformat()}"},
        headers=_headers(
            actor["csrf"],
            **{"If-Match": f'"{version}"', "Idempotency-Key": f"settings422-{tag}-0001"},
        ),
    )
    assert created.status_code == 201, created.text
    return {"version": version, "candidate": created.json()["data"]["candidate_version"]}


def _activate(client, actor: dict, prepared: dict, *, tag: str) -> int:
    validated = client.post(
        "/api/v1/settings/branding/validate",
        json={"candidate_version": prepared["candidate"]},
        headers=_headers(actor["csrf"], **{"Idempotency-Key": f"settings422-val-{tag}-0001"}),
    )
    assert validated.status_code == 202, validated.text
    activated = client.post(
        "/api/v1/settings/branding/activate",
        json={"candidate_version": prepared["candidate"]},
        headers=_headers(actor["csrf"], **{"If-Match": f'"{prepared["version"]}"'}),
    )
    assert activated.status_code == 200, activated.text
    return activated.json()["data"]["version"]


def test_revisions_list_rejects_out_of_range_limit(
    client,
    settings_setup,
    switch_settings_actor,
):
    switch_settings_actor(settings_setup["reader"])

    denied = client.get(
        "/api/v1/settings/branding/revisions",
        params={"limit": 101},
        headers=ORIGIN,
    )
    _assert_validation(denied, "limit")

    allowed = client.get(
        "/api/v1/settings/branding/revisions",
        params={"limit": 1},
        headers=ORIGIN,
    )
    assert allowed.status_code == 200, allowed.text


def test_revision_detail_rejects_non_integer_version(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    _create_candidate(client, writer, tag="detail")

    denied = client.get("/api/v1/settings/branding/revisions/not-an-int", headers=ORIGIN)
    _assert_validation(denied, "candidate_version")

    allowed = client.get("/api/v1/settings/branding/revisions/1", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_put_setting_rejects_missing_value(client, settings_setup, switch_settings_actor):
    writer = switch_settings_actor(settings_setup["writer"])
    version = _current_version(client)

    denied = client.put(
        "/api/v1/settings/branding/footer_link",
        json={},
        headers=_headers(
            writer["csrf"],
            **{"If-Match": f'"{version}"', "Idempotency-Key": "settings422-put-0001"},
        ),
    )
    _assert_validation(denied, "value")

    allowed = client.put(
        "/api/v1/settings/branding/footer_link",
        json={"value": "https://example.test"},
        headers=_headers(
            writer["csrf"],
            **{"If-Match": f'"{version}"', "Idempotency-Key": "settings422-put-0002"},
        ),
    )
    assert allowed.status_code == 201, allowed.text


def test_validate_rejects_missing_candidate_version(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    prepared = _create_candidate(client, writer, tag="validate")

    denied = client.post(
        "/api/v1/settings/branding/validate",
        json={},
        headers=_headers(writer["csrf"], **{"Idempotency-Key": "settings422-val-0001"}),
    )
    _assert_validation(denied, "candidate_version")

    allowed = client.post(
        "/api/v1/settings/branding/validate",
        json={"candidate_version": prepared["candidate"]},
        headers=_headers(writer["csrf"], **{"Idempotency-Key": "settings422-val-0002"}),
    )
    assert allowed.status_code == 202, allowed.text


def test_activate_rejects_missing_candidate_version(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    prepared = _create_candidate(client, writer, tag="activate")

    denied = client.post(
        "/api/v1/settings/branding/activate",
        json={},
        headers=_headers(writer["csrf"], **{"If-Match": f'"{prepared["version"]}"'}),
    )
    _assert_validation(denied, "candidate_version")

    _activate(client, writer, prepared, tag="activate")


def test_rollback_rejects_missing_target_version(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    prepared = _create_candidate(client, writer, tag="rollback")
    version = _activate(client, writer, prepared, tag="rollback")

    denied = client.post(
        "/api/v1/settings/branding/rollback",
        json={},
        headers=_headers(
            writer["csrf"],
            **{"If-Match": f'"{version}"', "Idempotency-Key": "settings422-rb-0001"},
        ),
    )
    _assert_validation(denied, "target_version")

    allowed = client.post(
        "/api/v1/settings/branding/rollback",
        json={"target_version": 1},
        headers=_headers(
            writer["csrf"],
            **{"If-Match": f'"{version}"', "Idempotency-Key": "settings422-rb-0002"},
        ),
    )
    assert allowed.status_code == 201, allowed.text
