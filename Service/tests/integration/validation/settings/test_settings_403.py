"""403 负向覆盖：settings 6 格 —— 有效会话 + 缺权限必拒。

六格全部经 `settings/api.py:66-83` 的 `_context`：`_actor`（无会话 → 401）→
`_tenant_id` → `_require_permission`（`identity/api.py:178-179`，raise
FORBIDDEN/403）→ 仅 mutation 才 `check_csrf` 与 `require_mfa_verified`。
权限判定在 CSRF、MFA、If-Match、查找之前，所以 403 只可能来自权限码缺失。

    GET  /settings/branding/revisions            api.py:152 → :161  settings.read    perm
    GET  /settings/branding/revisions/{version}  api.py:178 → :184  settings.read    perm
    POST /settings/branding/validate             api.py:201 → :211  settings.write   perm
    POST /settings/branding/activate             api.py:230 → :239  settings.write   perm
    POST /settings/branding/defaults             api.py:270 → :281  settings.write   perm
    POST /settings/branding/rollback             api.py:303 → :313  settings.write   perm

负向一律用 `denied`（零权限码的 active 会话），并带该会话自己的正确 CSRF
（写请求）与合法 If-Match/Idempotency-Key，只让权限码一项缺失；否则 CSRF 失败
同样是 403，会假绿。正向反证换 `reader`（仅 settings.read）或 `writer`
（read+write，`switch_settings_actor` 会完成 MFA 验证）取真实业务码。
"""

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, **extra: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": csrf, **extra}


def _prepare_candidate(client, actor: dict, *, tag: str) -> dict:
    """writer 建一个候选版本（candidate），供 validate/activate/rollback 使用。"""
    current = client.get("/api/v1/settings/branding", headers=ORIGIN)
    assert current.status_code == 200, current.text
    version = current.json()["data"]["version"]
    created = client.put(
        "/api/v1/settings/branding/footer_text",
        json={"value": f"403 覆盖 {tag}"},
        headers=_headers(
            actor["csrf"],
            **{
                "If-Match": f'"{version}"',
                "Idempotency-Key": f"settings403-create-{tag}-0001",
            },
        ),
    )
    assert created.status_code == 201, created.text
    return {"version": version, "candidate": created.json()["data"]["candidate_version"]}


def _activate_candidate(client, actor: dict, prepared: dict, *, tag: str) -> int:
    validated = client.post(
        "/api/v1/settings/branding/validate",
        json={"candidate_version": prepared["candidate"]},
        headers=_headers(actor["csrf"], **{"Idempotency-Key": f"settings403-val-{tag}-0001"}),
    )
    assert validated.status_code == 202, validated.text
    activated = client.post(
        "/api/v1/settings/branding/activate",
        json={"candidate_version": prepared["candidate"]},
        headers=_headers(actor["csrf"], **{"If-Match": f'"{prepared["version"]}"'}),
    )
    assert activated.status_code == 200, activated.text
    return activated.json()["data"]["version"]


def _assert_forbidden(response) -> None:
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_revisions_list_forbidden_without_read_permission(
    client,
    settings_setup,
    switch_settings_actor,
):
    prepared = _prepare_candidate(
        client,
        switch_settings_actor(settings_setup["writer"]),
        tag="list",
    )

    switch_settings_actor(settings_setup["denied"])
    denied = client.get("/api/v1/settings/branding/revisions", headers=ORIGIN)
    _assert_forbidden(denied)

    switch_settings_actor(settings_setup["reader"])
    allowed = client.get("/api/v1/settings/branding/revisions", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text
    assert prepared["candidate"] >= 1


def test_revision_detail_forbidden_without_read_permission(
    client,
    settings_setup,
    switch_settings_actor,
):
    prepared = _prepare_candidate(
        client,
        switch_settings_actor(settings_setup["writer"]),
        tag="detail",
    )

    switch_settings_actor(settings_setup["denied"])
    denied = client.get(
        f"/api/v1/settings/branding/revisions/{prepared['candidate']}",
        headers=ORIGIN,
    )
    _assert_forbidden(denied)

    switch_settings_actor(settings_setup["reader"])
    allowed = client.get(
        f"/api/v1/settings/branding/revisions/{prepared['candidate']}",
        headers=ORIGIN,
    )
    assert allowed.status_code == 200, allowed.text


def test_validate_forbidden_without_write_permission(
    client,
    settings_setup,
    switch_settings_actor,
    mfa_actor_without_settings_write,
):
    prepared = _prepare_candidate(
        client,
        switch_settings_actor(settings_setup["writer"]),
        tag="validate",
    )

    denied_actor = switch_settings_actor(mfa_actor_without_settings_write)
    denied = client.post(
        "/api/v1/settings/branding/validate",
        json={"candidate_version": prepared["candidate"]},
        headers=_headers(
            denied_actor["csrf"],
            **{"Idempotency-Key": "settings403-validate-0001"},
        ),
    )
    _assert_forbidden(denied)

    allowed_actor = switch_settings_actor(settings_setup["writer"])
    allowed = client.post(
        "/api/v1/settings/branding/validate",
        json={"candidate_version": prepared["candidate"]},
        headers=_headers(
            allowed_actor["csrf"],
            **{"Idempotency-Key": "settings403-validate-0001"},
        ),
    )
    assert allowed.status_code == 202, allowed.text


def test_activate_forbidden_without_write_permission(
    client,
    settings_setup,
    switch_settings_actor,
    mfa_actor_without_settings_write,
):
    prepared = _prepare_candidate(
        client,
        switch_settings_actor(settings_setup["writer"]),
        tag="activate",
    )

    denied_actor = switch_settings_actor(mfa_actor_without_settings_write)
    denied = client.post(
        "/api/v1/settings/branding/activate",
        json={"candidate_version": prepared["candidate"]},
        headers=_headers(denied_actor["csrf"], **{"If-Match": f'"{prepared["version"]}"'}),
    )
    _assert_forbidden(denied)

    allowed_actor = switch_settings_actor(settings_setup["writer"])
    current_version = _activate_candidate(client, allowed_actor, prepared, tag="activate")
    assert current_version >= 1


def test_restore_defaults_forbidden_without_write_permission(
    client,
    settings_setup,
    switch_settings_actor,
    mfa_actor_without_settings_write,
):
    writer = switch_settings_actor(settings_setup["writer"])
    state = _prepare_candidate(client, writer, tag="defaults")
    version = _activate_candidate(client, writer, state, tag="defaults")

    denied_actor = switch_settings_actor(mfa_actor_without_settings_write)
    denied = client.post(
        "/api/v1/settings/branding/defaults",
        headers=_headers(
            denied_actor["csrf"],
            **{
                "If-Match": f'"{version}"',
                "Idempotency-Key": "settings403-defaults-0001",
            },
        ),
    )
    _assert_forbidden(denied)

    allowed_actor = switch_settings_actor(settings_setup["writer"])
    allowed = client.post(
        "/api/v1/settings/branding/defaults",
        headers=_headers(
            allowed_actor["csrf"],
            **{
                "If-Match": f'"{version}"',
                "Idempotency-Key": "settings403-defaults-0002",
            },
        ),
    )
    assert allowed.status_code == 201, allowed.text


def test_rollback_forbidden_without_write_permission(
    client,
    settings_setup,
    switch_settings_actor,
    mfa_actor_without_settings_write,
):
    writer = switch_settings_actor(settings_setup["writer"])
    state = _prepare_candidate(client, writer, tag="rollback")
    version = _activate_candidate(client, writer, state, tag="rollback")

    denied_actor = switch_settings_actor(mfa_actor_without_settings_write)
    denied = client.post(
        "/api/v1/settings/branding/rollback",
        json={"target_version": 1},
        headers=_headers(
            denied_actor["csrf"],
            **{
                "If-Match": f'"{version}"',
                "Idempotency-Key": "settings403-rollback-0001",
            },
        ),
    )
    _assert_forbidden(denied)

    allowed_actor = switch_settings_actor(settings_setup["writer"])
    allowed = client.post(
        "/api/v1/settings/branding/rollback",
        json={"target_version": 1},
        headers=_headers(
            allowed_actor["csrf"],
            **{
                "If-Match": f'"{version}"',
                "Idempotency-Key": "settings403-rollback-0002",
            },
        ),
    )
    assert allowed.status_code == 201, allowed.text
