"""F20.03-A announcement lifecycle and tenant boundaries."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from tests.integration.announcements.conftest import ORIGIN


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


def _body(setup: dict, **overrides) -> dict:
    value = {
        "title": "十月服务公告",
        "body": "本周六 20:00 进行例行维护。",
        "organization_ids": [setup["org_a"]["id"]],
        "expires_at": (datetime.now(UTC) + timedelta(days=2))
        .isoformat()
        .replace("+00:00", "Z"),
    }
    value.update(overrides)
    return value


def _create(client, actor: dict, body: dict, key: str = "announcement-create-k1"):
    return client.post(
        "/api/v1/announcements",
        json=body,
        headers=_headers(actor, idempotency_key=key),
    )


def test_announcement_routes_require_m_permissions_and_csrf(
    client,
    announcement_setup,
    switch_actor,
):
    assert client.get("/api/v1/announcements").status_code == 401

    switch_actor(announcement_setup["actors"]["no_permission"])
    hidden = client.get("/api/v1/announcements")
    assert hidden.status_code == 403
    assert hidden.json()["error"]["code"] == "FORBIDDEN"

    reader = switch_actor(announcement_setup["actors"]["reader"])
    body = _body(announcement_setup)
    missing_csrf = client.post(
        "/api/v1/announcements",
        json=body,
        headers={
            **ORIGIN,
            "Idempotency-Key": "announcement-reader-create",
        },
    )
    assert missing_csrf.status_code == 403
    denied_create = client.post(
        "/api/v1/announcements",
        json=body,
        headers=_headers(
            reader,
            idempotency_key="announcement-reader-create",
        ),
    )
    assert denied_create.status_code == 403


def test_create_is_persistent_idempotent_and_returns_safe_draft(
    client,
    announcement_setup,
    switch_actor,
):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    body = _body(
        announcement_setup,
        body="<script>alert('displayed literally')</script>",
        organization_ids=[
            announcement_setup["org_a"]["id"],
            announcement_setup["org_b"]["id"],
        ],
    )

    first = _create(client, writer, body)
    assert first.status_code == 201, first.text
    created = first.json()["data"]
    assert created["published"] is False
    assert created["body"] == body["body"]
    assert {row["id"] for row in created["organizations"]} == {
        body["organization_ids"][0],
        body["organization_ids"][1],
    }
    assert first.headers["etag"] == '"1"'
    assert first.headers["cache-control"] == "no-store"

    replay = _create(client, writer, body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["id"] == created["id"]

    changed = _create(client, writer, {**body, "title": "不同公告"})
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "STATE_CONFLICT"


@pytest.mark.parametrize("field", ["organization_ids", "expires_at"])
def test_create_rejects_empty_or_invalid_audience_and_time(
    client,
    announcement_setup,
    switch_actor,
    field,
):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    overrides = {
        "organization_ids": [],
        "expires_at": "not-a-date",
    }
    body = _body(announcement_setup, **{field: overrides[field]})
    response = _create(
        client,
        writer,
        body,
        key=f"announcement-invalid-{field}",
    )
    assert response.status_code == 422


def test_create_rejects_duplicate_disabled_and_cross_tenant_organizations(
    client,
    announcement_setup,
    switch_actor,
):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    cases = (
        (
            [
                announcement_setup["org_a"]["id"],
                announcement_setup["org_a"]["id"],
            ],
            "duplicate",
        ),
        ([announcement_setup["disabled_org"]["id"]], "disabled"),
        ([announcement_setup["other_org"]["id"]], "foreign"),
    )
    for organization_ids, suffix in cases:
        response = _create(
            client,
            writer,
            _body(announcement_setup, organization_ids=organization_ids),
            key=f"announcement-audience-{suffix}",
        )
        assert response.status_code == 422, response.text


def test_publish_edit_and_stop_use_versions_and_preserve_history(
    client,
    announcement_setup,
    switch_actor,
):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(client, writer, _body(announcement_setup)).json()["data"]

    published = client.patch(
        f"/api/v1/announcements/{created['id']}",
        json={
            "published": True,
            "organization_ids": [announcement_setup["org_b"]["id"]],
        },
        headers=_headers(writer, version=1),
    )
    assert published.status_code == 200, published.text
    assert published.json()["data"]["published"] is True
    assert published.headers["etag"] == '"2"'

    stale = client.patch(
        f"/api/v1/announcements/{created['id']}",
        json={"title": "旧版本编辑"},
        headers=_headers(writer, version=1),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "STATE_CONFLICT"

    stopped = client.delete(
        f"/api/v1/announcements/{created['id']}",
        headers=_headers(writer, version=2),
    )
    assert stopped.status_code == 204

    detail = client.get(f"/api/v1/announcements/{created['id']}")
    assert detail.status_code == 200
    assert detail.json()["data"]["published"] is False
    assert detail.json()["data"]["version"] == 3


def test_publish_rejects_expired_deadline(
    client,
    announcement_setup,
    switch_actor,
):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(
        client,
        writer,
        _body(
            announcement_setup,
            expires_at=(datetime.now(UTC) - timedelta(minutes=1))
            .isoformat()
            .replace("+00:00", "Z"),
        ),
    ).json()["data"]
    response = client.patch(
        f"/api/v1/announcements/{created['id']}",
        json={"published": True},
        headers=_headers(writer, version=1),
    )
    assert response.status_code == 422


def test_list_search_cursor_and_tenant_isolation(
    client,
    announcement_setup,
    switch_actor,
):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    first = _create(
        client,
        writer,
        _body(announcement_setup, title="100% 安全维护"),
        key="announcement-list-one",
    ).json()["data"]
    second = _create(
        client,
        writer,
        _body(announcement_setup, title="第二公告"),
        key="announcement-list-two",
    ).json()["data"]
    assert first["id"] != second["id"]

    page_one = client.get("/api/v1/announcements?limit=1")
    assert page_one.status_code == 200
    assert len(page_one.json()["data"]) == 1
    cursor = page_one.json()["page"]["next_cursor"]
    page_two = client.get(
        "/api/v1/announcements",
        params={"limit": 1, "cursor": cursor},
    )
    assert page_two.status_code == 200
    assert len(page_two.json()["data"]) == 1

    literal = client.get("/api/v1/announcements", params={"q": "100%"})
    assert [row["id"] for row in literal.json()["data"]] == [first["id"]]
    rebound = client.get(
        "/api/v1/announcements",
        params={"q": "different", "cursor": cursor},
    )
    assert rebound.status_code == 400

    other = switch_actor(announcement_setup["actors"]["other_writer"])
    assert client.get(f"/api/v1/announcements/{first['id']}").status_code == 404
    assert other["member_id"]


def test_organization_picker_returns_only_same_tenant_organizations(
    client,
    announcement_setup,
    switch_actor,
):
    switch_actor(announcement_setup["actors"]["reader"])
    response = client.get("/api/v1/announcements/organizations")
    assert response.status_code == 200
    ids = {row["id"] for row in response.json()["data"]}
    assert announcement_setup["org_a"]["id"] in ids
    assert announcement_setup["org_b"]["id"] in ids
    assert announcement_setup["disabled_org"]["id"] in ids
    assert announcement_setup["other_org"]["id"] not in ids


def test_patch_content_keeps_audience_and_stopping_draft_is_idempotent(
    client,
    announcement_setup,
    switch_actor,
):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(client, writer, _body(announcement_setup)).json()["data"]

    updated = client.patch(
        f"/api/v1/announcements/{created['id']}",
        json={
            "title": "更新后的草稿",
            "body": "新的安全正文",
            "expires_at": None,
        },
        headers=_headers(writer, version=1),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["title"] == "更新后的草稿"
    assert updated.json()["data"]["expires_at"] is None
    assert updated.json()["data"]["organizations"] == created["organizations"]
    assert updated.json()["data"]["version"] == 2

    stopped = client.delete(
        f"/api/v1/announcements/{created['id']}",
        headers=_headers(writer, version=2),
    )
    assert stopped.status_code == 204
    detail = client.get(f"/api/v1/announcements/{created['id']}")
    assert detail.json()["data"]["version"] == 2


def test_expired_idempotency_record_can_be_reused(
    client,
    announcement_setup,
    switch_actor,
):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    first = _create(
        client,
        writer,
        _body(announcement_setup, title="第一次公告"),
        key="announcement-expired-idempotency",
    )
    assert first.status_code == 201
    with announcement_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE idempotency_records SET expires_at=UTC_TIMESTAMP(6)-"
                    "INTERVAL 1 SECOND WHERE `key`=:key"
            ),
            {"key": "announcement-expired-idempotency"},
        )
    second = _create(
        client,
        writer,
        _body(announcement_setup, title="过期后新公告"),
        key="announcement-expired-idempotency",
    )
    assert second.status_code == 201
    assert second.json()["data"]["id"] != first.json()["data"]["id"]


def test_missing_audience_and_malformed_cursor_fail_closed(
    client,
    announcement_setup,
    switch_actor,
):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    missing = _create(
        client,
        writer,
        _body(
            announcement_setup,
            organization_ids=["ffffffff-ffff-4fff-8fff-ffffffffffff"],
        ),
        key="announcement-missing-organization",
    )
    assert missing.status_code == 422

    invalid_cursor = client.get(
        "/api/v1/announcements",
        params={"cursor": "not-a-valid-cursor"},
    )
    assert invalid_cursor.status_code == 400


def test_naive_expiry_and_patch_validation_fail_closed(
    client,
    announcement_setup,
    switch_actor,
):
    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(
        client,
        writer,
        _body(
            announcement_setup,
            expires_at="2026-10-30T12:00:00",
        ),
        key="announcement-naive-expiry",
    )
    assert created.status_code == 201, created.text

    empty_patch = client.patch(
        f"/api/v1/announcements/{created.json()['data']['id']}",
        json={},
        headers=_headers(writer, version=1),
    )
    assert empty_patch.status_code == 422

    null_title = client.patch(
        f"/api/v1/announcements/{created.json()['data']['id']}",
        json={"title": None},
        headers=_headers(writer, version=1),
    )
    assert null_title.status_code == 422

    drafts = client.get(
        "/api/v1/announcements",
        params={"published": "false"},
    )
    assert [row["id"] for row in drafts.json()["data"]] == [
        created.json()["data"]["id"]
    ]
    published = client.get(
        "/api/v1/announcements",
        params={"published": "true"},
    )
    assert published.json()["data"] == []


def test_publish_revalidates_existing_audience_after_organization_disabled(
    client,
    announcement_setup,
    switch_actor,
    db_engine,
):
    from sqlalchemy.orm import Session

    from app.modules.identity.models import Organization

    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(client, writer, _body(announcement_setup)).json()["data"]
    with Session(db_engine) as session:
        org = session.get(
            Organization, (announcement_setup["tenant"]["id"], announcement_setup["org_a"]["id"])
        )
        org.enabled = False
        session.commit()
    response = client.patch(
        f"/api/v1/announcements/{created['id']}",
        json={"published": True},
        headers=_headers(writer, version=created["version"]),
    )
    assert response.status_code == 422, response.text


def test_patch_announcement_without_if_match_is_428(
    client,
    announcement_setup,
    switch_actor,
):
    """缺 If-Match → 428 PRECONDITION_REQUIRED；带上正确版本则不是 428。"""

    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(client, writer, _body(announcement_setup)).json()["data"]
    url = f"/api/v1/announcements/{created['id']}"

    missing = client.patch(url, json={"title": "缺头编辑"}, headers=_headers(writer))
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.patch(
        url,
        json={"title": "带头编辑"},
        headers=_headers(writer, version=1),
    )
    assert with_version.status_code != 428, with_version.text
    assert with_version.json()["data"]["title"] == "带头编辑"


def test_delete_announcement_without_if_match_is_428(
    client,
    announcement_setup,
    switch_actor,
):
    """缺 If-Match → 428 PRECONDITION_REQUIRED，且请求没有被当作删除执行。"""

    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(client, writer, _body(announcement_setup)).json()["data"]
    url = f"/api/v1/announcements/{created['id']}"

    missing = client.delete(url, headers=_headers(writer))
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    still_there = client.get(url)
    assert still_there.status_code == 200, still_there.text
    assert still_there.json()["data"]["title"] == created["title"]

    with_version = client.delete(url, headers=_headers(writer, version=created["version"]))
    assert with_version.status_code == 204, with_version.text


def test_delete_announcement_with_multiple_if_match_headers_is_400(
    client,
    announcement_setup,
    switch_actor,
):
    """同一请求带多个 If-Match 字段 → 400，不允许降级成其中一个业务版本。"""

    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(client, writer, _body(announcement_setup)).json()["data"]
    url = f"/api/v1/announcements/{created['id']}"

    headers = [*_headers(writer).items(), ("If-Match", '"1"'), ("If-Match", '"2"')]
    multiple = client.delete(url, headers=headers)
    assert multiple.status_code == 400, multiple.text
    assert multiple.json()["error"]["code"] == "INVALID_REQUEST"


@pytest.mark.parametrize(
    "if_match",
    ['1', 'W/"1"', '"1", "2"', "*", '""', '"0"'],
)
def test_delete_announcement_malformed_if_match_is_400(
    client,
    announcement_setup,
    switch_actor,
    if_match,
):
    """非「带引号正整数」的 If-Match 一律 400：裸版本/弱 ETag/逗号列表/wildcard 都不降级。"""

    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(client, writer, _body(announcement_setup)).json()["data"]
    url = f"/api/v1/announcements/{created['id']}"

    headers = _headers(writer)
    headers["If-Match"] = if_match
    wrong = client.delete(url, headers=headers)
    assert wrong.status_code == 400, wrong.text
    assert wrong.json()["error"]["code"] == "INVALID_REQUEST"


def test_stop_announcement_with_stale_if_match_is_409(
    client, announcement_setup, switch_actor
):
    """已发布公告用过期 If-Match 停止 → 409 STATE_CONFLICT（announcements/service.py:551）。

    该函数先判 `published`（未发布直接 204）再比版本，所以样本必须先发布；
    同一个 DELETE 换成当前版本 2 必须 204，用来证明 409 来自版本这一层。
    """

    writer = switch_actor(announcement_setup["actors"]["writer"])
    created = _create(client, writer, _body(announcement_setup)).json()["data"]
    published = client.patch(
        f"/api/v1/announcements/{created['id']}",
        json={
            "published": True,
            "organization_ids": [announcement_setup["org_b"]["id"]],
        },
        headers=_headers(writer, version=1),
    )
    assert published.status_code == 200, published.text

    stale = client.delete(
        f"/api/v1/announcements/{created['id']}",
        headers=_headers(writer, version=1),
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "STATE_CONFLICT"

    current = client.delete(
        f"/api/v1/announcements/{created['id']}",
        headers=_headers(writer, version=2),
    )
    assert current.status_code == 204, current.text
