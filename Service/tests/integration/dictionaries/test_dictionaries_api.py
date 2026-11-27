"""F20.03-B dictionary lifecycle and tenant boundaries."""

import pytest
from sqlalchemy import text

from tests.integration.dictionaries.conftest import ORIGIN


def _headers(
    actor: dict,
    *,
    idempotency_key: str | None = None,
    version: int | None = None,
) -> dict[str, str]:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if idempotency_key is not None:
        value["Idempotency-Key"] = idempotency_key
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def _body(**overrides) -> dict:
    value = {
        "category": "contact_source",
        "code": "offline_event",
        "label": "线下活动",
        "enabled": True,
    }
    value.update(overrides)
    return value


def _create(client, actor: dict, body: dict, key: str = "dictionary-create-k1"):
    return client.post(
        "/api/v1/dictionaries",
        json=body,
        headers=_headers(actor, idempotency_key=key),
    )


def test_dictionary_routes_require_m_permissions_and_csrf(
    client,
    dictionary_setup,
    switch_dictionary_actor,
):
    assert client.get("/api/v1/dictionaries").status_code == 401

    switch_dictionary_actor(dictionary_setup["actors"]["no_permission"])
    hidden = client.get("/api/v1/dictionaries")
    assert hidden.status_code == 403
    assert hidden.json()["error"]["code"] == "FORBIDDEN"

    reader = switch_dictionary_actor(dictionary_setup["actors"]["reader"])
    missing_csrf = client.post(
        "/api/v1/dictionaries",
        json=_body(),
        headers={
            **ORIGIN,
            "Idempotency-Key": "dictionary-reader-create",
        },
    )
    assert missing_csrf.status_code == 403
    denied = client.post(
        "/api/v1/dictionaries",
        json=_body(),
        headers=_headers(reader, idempotency_key="dictionary-reader-create"),
    )
    assert denied.status_code == 403


def test_create_normalizes_code_and_uses_persistent_idempotency(
    client,
    dictionary_setup,
    switch_dictionary_actor,
):
    writer = switch_dictionary_actor(dictionary_setup["actors"]["writer"])
    body = _body(code="  Offline_Event  ", label="  线下活动  ")

    first = _create(client, writer, body)
    assert first.status_code == 201, first.text
    created = first.json()["data"]
    assert created["category"] == "contact_source"
    assert created["code"] == "offline_event"
    assert created["label"] == "线下活动"
    assert created["enabled"] is True
    assert first.headers["etag"] == '"1"'
    assert first.headers["location"].endswith(created["id"])
    assert first.headers["cache-control"] == "no-store"

    replay = _create(client, writer, body)
    assert replay.status_code == 200
    assert replay.json()["data"]["id"] == created["id"]

    changed = _create(client, writer, _body(label="不同标签"))
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "STATE_CONFLICT"

    duplicate = _create(
        client,
        writer,
        _body(code="OFFLINE_EVENT"),
        key="dictionary-create-duplicate",
    )
    assert duplicate.status_code == 409


@pytest.mark.parametrize(
    "overrides",
    [
        {"category": "unknown"},
        {"code": "x"},
        {"code": "bad code"},
        {"label": ""},
        {"label": "x" * 121},
    ],
)
def test_create_rejects_invalid_dictionary_shape(
    client,
    dictionary_setup,
    switch_dictionary_actor,
    overrides,
):
    writer = switch_dictionary_actor(dictionary_setup["actors"]["writer"])
    response = _create(
        client,
        writer,
        _body(**overrides),
        key=f"dictionary-invalid-{next(iter(overrides))}-{len(str(overrides))}",
    )
    assert response.status_code == 422


def test_patch_only_changes_label_enabled_and_uses_exact_version(
    client,
    dictionary_setup,
    switch_dictionary_actor,
):
    writer = switch_dictionary_actor(dictionary_setup["actors"]["writer"])
    created = _create(client, writer, _body()).json()["data"]

    updated = client.patch(
        f"/api/v1/dictionaries/{created['id']}",
        json={"label": "线下会议", "enabled": False},
        headers=_headers(writer, version=1),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["code"] == "offline_event"
    assert updated.json()["data"]["label"] == "线下会议"
    assert updated.json()["data"]["enabled"] is False
    assert updated.headers["etag"] == '"2"'

    stale = client.patch(
        f"/api/v1/dictionaries/{created['id']}",
        json={"enabled": True},
        headers=_headers(writer, version=1),
    )
    assert stale.status_code == 409

    immutable = client.patch(
        f"/api/v1/dictionaries/{created['id']}",
        json={"code": "new_code"},
        headers=_headers(writer, version=2),
    )
    assert immutable.status_code == 422

    enabled = client.patch(
        f"/api/v1/dictionaries/{created['id']}",
        json={"enabled": True},
        headers=_headers(writer, version=2),
    )
    assert enabled.status_code == 200
    assert enabled.json()["data"]["enabled"] is True
    assert enabled.json()["data"]["version"] == 3

    relabeled = client.patch(
        f"/api/v1/dictionaries/{created['id']}",
        json={"label": "最终标签"},
        headers=_headers(writer, version=3),
    )
    assert relabeled.status_code == 200
    assert relabeled.json()["data"]["label"] == "最终标签"
    assert relabeled.json()["data"]["version"] == 4


def test_list_search_cursor_and_tenant_isolation(
    client,
    dictionary_setup,
    switch_dictionary_actor,
):
    writer = switch_dictionary_actor(dictionary_setup["actors"]["writer"])
    first = _create(
        client,
        writer,
        _body(code="percent_source", label="100% 来源"),
        key="dictionary-list-one",
    ).json()["data"]
    second = _create(
        client,
        writer,
        _body(category="customer_tier", code="vip", label="重点客户"),
        key="dictionary-list-two",
    ).json()["data"]
    assert first["id"] != second["id"]

    page = client.get("/api/v1/dictionaries", params={"limit": 1})
    assert page.status_code == 200
    assert len(page.json()["data"]) == 1
    cursor = page.json()["page"]["next_cursor"]
    next_page = client.get(
        "/api/v1/dictionaries",
        params={"limit": 1, "cursor": cursor},
    )
    assert next_page.status_code == 200

    literal = client.get("/api/v1/dictionaries", params={"q": "100%"})
    assert [row["id"] for row in literal.json()["data"]] == [first["id"]]
    category = client.get(
        "/api/v1/dictionaries",
        params={"category": "customer_tier"},
    )
    assert [row["id"] for row in category.json()["data"]] == [second["id"]]
    rebound = client.get(
        "/api/v1/dictionaries",
        params={"q": "different", "cursor": cursor},
    )
    assert rebound.status_code == 400

    switch_dictionary_actor(dictionary_setup["actors"]["other_writer"])
    assert client.get(f"/api/v1/dictionaries/{first['id']}").status_code == 404
    assert client.get("/api/v1/dictionaries").json()["data"] == []


def test_detail_etag_no_delete_and_expired_idempotency_reuse(
    client,
    dictionary_setup,
    switch_dictionary_actor,
):
    writer = switch_dictionary_actor(dictionary_setup["actors"]["writer"])
    first = _create(
        client,
        writer,
        _body(),
        key="dictionary-expired-idempotency",
    )
    detail = client.get(f"/api/v1/dictionaries/{first.json()['data']['id']}")
    assert detail.status_code == 200
    assert detail.headers["etag"] == '"1"'
    assert client.delete(
        f"/api/v1/dictionaries/{first.json()['data']['id']}",
        headers=_headers(writer, version=1),
    ).status_code == 405

    with dictionary_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE idempotency_records SET expires_at=UTC_TIMESTAMP(6)-"
                "INTERVAL 1 SECOND WHERE `key`=:key"
            ),
            {"key": "dictionary-expired-idempotency"},
        )
    second = _create(
        client,
        writer,
        _body(code="expired_event", label="过期后新值"),
        key="dictionary-expired-idempotency",
    )
    assert second.status_code == 201
    assert second.json()["data"]["id"] != first.json()["data"]["id"]


def test_patch_missing_row_and_invalid_patch_shapes(
    client,
    dictionary_setup,
    switch_dictionary_actor,
):
    writer = switch_dictionary_actor(dictionary_setup["actors"]["writer"])
    missing = client.patch(
        "/api/v1/dictionaries/ffffffff-ffff-4fff-8fff-ffffffffffff",
        json={"label": "不存在"},
        headers=_headers(writer, version=1),
    )
    assert missing.status_code == 404

    created = _create(
        client,
        writer,
        _body(code="validation_source"),
        key="dictionary-validation-source",
    ).json()["data"]
    empty = client.patch(
        f"/api/v1/dictionaries/{created['id']}",
        json={},
        headers=_headers(writer, version=1),
    )
    assert empty.status_code == 422
    null_label = client.patch(
        f"/api/v1/dictionaries/{created['id']}",
        json={"label": None},
        headers=_headers(writer, version=1),
    )
    assert null_label.status_code == 422


def test_filters_and_cursor_anchor_revalidation(
    client,
    dictionary_setup,
    switch_dictionary_actor,
):
    writer = switch_dictionary_actor(dictionary_setup["actors"]["writer"])
    first = _create(
        client,
        writer,
        _body(code="disabled_source"),
        key="dictionary-filter-disabled",
    ).json()["data"]
    second = _create(
        client,
        writer,
        _body(code="enabled_source"),
        key="dictionary-filter-enabled",
    ).json()["data"]
    disabled = client.patch(
        f"/api/v1/dictionaries/{first['id']}",
        json={"enabled": False},
        headers=_headers(writer, version=1),
    )
    assert disabled.status_code == 200

    disabled_rows = client.get(
        "/api/v1/dictionaries",
        params={"enabled": "false"},
    )
    assert [row["id"] for row in disabled_rows.json()["data"]] == [first["id"]]
    enabled_rows = client.get(
        "/api/v1/dictionaries",
        params={"enabled": "true"},
    )
    assert [row["id"] for row in enabled_rows.json()["data"]] == [second["id"]]

    page = client.get("/api/v1/dictionaries", params={"limit": 1})
    cursor = page.json()["page"]["next_cursor"]
    anchor_id = page.json()["data"][0]["id"]
    with dictionary_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE FROM dictionaries "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": dictionary_setup["tenant"]["id"],
                "id": anchor_id,
            },
        )
    stale_anchor = client.get(
        "/api/v1/dictionaries",
        params={"limit": 1, "cursor": cursor},
    )
    assert stale_anchor.status_code == 400


def test_patch_dictionary_without_if_match_is_428(
    client,
    dictionary_setup,
    switch_dictionary_actor,
):
    """PATCH /dictionaries/{id} 缺 If-Match → 428；带正确版本则不是 428。"""

    writer = switch_dictionary_actor(dictionary_setup["actors"]["writer"])
    created = _create(
        client,
        writer,
        _body(code="if_match_gap"),
        key="dictionary-428-patch",
    ).json()["data"]
    path = f"/api/v1/dictionaries/{created['id']}"

    missing = client.patch(path, json={"label": "缺头更新"}, headers=_headers(writer))
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.patch(
        path,
        json={"label": "带头更新"},
        headers=_headers(writer, version=1),
    )
    assert with_version.status_code != 428, with_version.text
    assert with_version.json()["data"]["label"] == "带头更新"
