"""T06-A1 quick replies API acceptance."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.modules.developer.models import IdempotencyRecord

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, *, idempotency_key: str | None = None, version: int | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _create(
    client,
    actor: dict,
    *,
    title: str = "欢迎语",
    organization_id: str | None = None,
    idempotency_key: str = "quick-reply-create-key",
):
    return client.post(
        "/api/v1/quick-replies",
        json={
            "title": title,
            "category": "售前",
            "body": "您好，感谢咨询。",
            "enabled": True,
            "organization_id": organization_id,
        },
        headers=_headers(actor["csrf"], idempotency_key=idempotency_key),
    )


def test_quick_reply_table_and_lookup_index_exist(db_engine, migrated):
    names = set(inspect(db_engine).get_table_names())
    assert "quick_replies" in names
    indexes = {
        row["name"] for row in inspect(db_engine).get_indexes("quick_replies")
    }
    assert "ix_quick_replies_tenant_org_enabled_created" in indexes


def test_quick_replies_require_session_and_scoped_permissions(
    client,
    quick_reply_setup,
):
    client.cookies.clear()
    assert client.get("/api/v1/quick-replies").status_code == 401

    no_permission = quick_reply_setup["switch"](
        quick_reply_setup["actors"]["no_permission"]
    )
    denied = client.get("/api/v1/quick-replies", headers=ORIGIN)
    denied_write = _create(client, no_permission, idempotency_key="no-permission-key")
    assert denied.status_code == 403
    assert denied_write.status_code == 403

    reader = quick_reply_setup["switch"](quick_reply_setup["actors"]["reader_a"])
    readable = client.get("/api/v1/quick-replies", headers=ORIGIN)
    read_only_write = _create(client, reader, idempotency_key="read-only-key")
    assert readable.status_code == 200
    assert read_only_write.status_code == 403


def test_quick_reply_writes_require_csrf_and_idempotency(
    client,
    quick_reply_setup,
):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    payload = {
        "title": "欢迎语",
        "category": None,
        "body": "您好，感谢咨询。",
        "enabled": True,
        "organization_id": None,
    }
    no_csrf = client.post(
        "/api/v1/quick-replies",
        json=payload,
        headers={**ORIGIN, "Idempotency-Key": "quick-reply-no-csrf"},
    )
    no_idempotency = client.post(
        "/api/v1/quick-replies",
        json=payload,
        headers={**ORIGIN, "X-CSRF-Token": actor["csrf"]},
    )
    assert no_csrf.status_code == 403
    assert no_idempotency.status_code == 400


def test_create_list_and_organization_scope(
    client,
    quick_reply_setup,
):
    writer_a = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    public = _create(
        client,
        writer_a,
        title="租户欢迎语",
        organization_id=None,
        idempotency_key="public-create-key",
    )
    org_a = _create(
        client,
        writer_a,
        title="一部话术",
        organization_id=quick_reply_setup["org_a"]["id"],
        idempotency_key="org-a-create-key",
    )
    writer_b = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_b"])
    org_b = _create(
        client,
        writer_b,
        title="二部话术",
        organization_id=quick_reply_setup["org_b"]["id"],
        idempotency_key="org-b-create-key",
    )
    assert (public.status_code, org_a.status_code, org_b.status_code) == (201, 201, 201)
    assert public.headers["etag"] == '"1"'
    assert public.headers["location"].endswith(public.json()["data"]["id"])

    quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    listed_a = client.get("/api/v1/quick-replies?limit=100", headers=ORIGIN)
    ids_a = {row["id"] for row in listed_a.json()["data"]}
    assert ids_a == {public.json()["data"]["id"], org_a.json()["data"]["id"]}

    public_writer = quick_reply_setup["switch"](
        quick_reply_setup["actors"]["public_writer"]
    )
    public_list = client.get("/api/v1/quick-replies?limit=100", headers=ORIGIN)
    assert {row["id"] for row in public_list.json()["data"]} == {
        public.json()["data"]["id"]
    }
    denied_org_create = _create(
        client,
        public_writer,
        title="非法组织话术",
        organization_id=quick_reply_setup["org_a"]["id"],
        idempotency_key="public-org-create-key",
    )
    assert denied_org_create.status_code == 403


def test_cross_org_detail_is_hidden(
    client,
    quick_reply_setup,
):
    writer_b = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_b"])
    org_b = _create(
        client,
        writer_b,
        organization_id=quick_reply_setup["org_b"]["id"],
        idempotency_key="cross-org-create-key",
    )
    quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    response = client.get(
        f"/api/v1/quick-replies/{org_b.json()['data']['id']}",
        headers=ORIGIN,
    )
    assert response.status_code == 404


def test_cross_tenant_quick_reply_is_hidden(
    client,
    quick_reply_setup,
):
    other_writer = quick_reply_setup["switch"](
        quick_reply_setup["actors"]["other_tenant_writer"]
    )
    other_public = _create(
        client,
        other_writer,
        title="其他租户话术",
        idempotency_key="other-tenant-create-key",
    )
    assert other_public.status_code == 201

    quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    detail = client.get(
        f"/api/v1/quick-replies/{other_public.json()['data']['id']}",
        headers=ORIGIN,
    )
    listed = client.get("/api/v1/quick-replies?limit=100", headers=ORIGIN)
    assert detail.status_code == 404
    assert listed.status_code == 200
    assert listed.json()["data"] == []


def test_create_is_idempotent_and_rejects_changed_intent(
    client,
    quick_reply_setup,
):
    writer = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    first = _create(client, writer, idempotency_key="same-quick-reply-key")
    replay = _create(client, writer, idempotency_key="same-quick-reply-key")
    changed = _create(
        client,
        writer,
        title="不同标题",
        idempotency_key="same-quick-reply-key",
    )
    assert first.status_code == 201
    assert replay.status_code == 200
    assert replay.json()["data"]["id"] == first.json()["data"]["id"]
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "STATE_CONFLICT"


def test_expired_create_idempotency_key_can_be_reused(
    client,
    quick_reply_setup,
    db_engine,
):
    writer = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    first = _create(client, writer, idempotency_key="expired-quick-reply-key")
    assert first.status_code == 201
    with Session(db_engine) as session:
        record = session.execute(
            select(IdempotencyRecord).where(
                IdempotencyRecord.operation == "quick_reply.create",
                IdempotencyRecord.key == "expired-quick-reply-key",
            )
        ).scalar_one()
        record.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        session.commit()

    reused = _create(
        client,
        writer,
        title="过期键的新意图",
        idempotency_key="expired-quick-reply-key",
    )
    assert reused.status_code == 201, reused.text
    assert reused.json()["data"]["id"] != first.json()["data"]["id"]


def test_concurrent_create_with_same_idempotency_key_converges(
    client,
    quick_reply_setup,
):
    writer = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    barrier = Barrier(2)

    def create_once():
        barrier.wait()
        return _create(client, writer, idempotency_key="concurrent-quick-reply-key")

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: create_once(), range(2)))

    assert sorted(response.status_code for response in responses) == [200, 201]
    assert len({response.json()["data"]["id"] for response in responses}) == 1


def test_patch_uses_current_version_and_scope_is_immutable(
    client,
    quick_reply_setup,
):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    created = _create(
        client,
        actor,
        organization_id=quick_reply_setup["org_a"]["id"],
        idempotency_key="patch-create-key",
    )
    path = f"/api/v1/quick-replies/{created.json()['data']['id']}"
    missing = client.patch(
        path,
        json={"title": "更新"},
        headers=_headers(actor["csrf"]),
    )
    stale = client.patch(
        path,
        json={"title": "更新"},
        headers=_headers(actor["csrf"], version=99),
    )
    changed_scope = client.patch(
        path,
        json={"organization_id": None},
        headers=_headers(actor["csrf"], version=1),
    )
    current = client.patch(
        path,
        json={"title": "更新"},
        headers=_headers(actor["csrf"], version=1),
    )
    assert missing.status_code == 428
    assert stale.status_code == 409
    assert changed_scope.status_code == 422
    assert current.status_code == 200
    assert current.json()["data"]["version"] == 2
    assert current.headers["etag"] == '"2"'


def test_delete_soft_disables_and_requires_current_version(
    client,
    quick_reply_setup,
):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    created = _create(
        client,
        actor,
        idempotency_key="delete-create-key",
    )
    path = f"/api/v1/quick-replies/{created.json()['data']['id']}"
    missing = client.delete(path, headers=_headers(actor["csrf"]))
    stale = client.delete(path, headers=_headers(actor["csrf"], version=99))
    disabled = client.delete(path, headers=_headers(actor["csrf"], version=1))
    replay = client.delete(path, headers=_headers(actor["csrf"], version=1))
    detail = client.get(path, headers=ORIGIN)
    enabled_list = client.get("/api/v1/quick-replies?enabled=true", headers=ORIGIN)
    disabled_list = client.get(
        "/api/v1/quick-replies?enabled=false",
        headers=ORIGIN,
    )
    assert (missing.status_code, stale.status_code, disabled.status_code, replay.status_code) == (
        428,
        409,
        204,
        204,
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["enabled"] is False
    assert enabled_list.json()["data"] == []
    assert [row["id"] for row in disabled_list.json()["data"]] == [
        created.json()["data"]["id"]
    ]


def test_search_treats_percent_and_underscore_as_literal_characters(
    client,
    quick_reply_setup,
):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    literal = _create(
        client,
        actor,
        title="折扣_100%",
        idempotency_key="literal-search-key",
    )
    unrelated = _create(
        client,
        actor,
        title="普通欢迎语",
        idempotency_key="literal-search-unrelated",
    )
    assert literal.status_code == unrelated.status_code == 201

    percent = client.get("/api/v1/quick-replies", params={"q": "%"}, headers=ORIGIN)
    underscore = client.get("/api/v1/quick-replies", params={"q": "_"}, headers=ORIGIN)
    assert [row["id"] for row in percent.json()["data"]] == [literal.json()["data"]["id"]]
    assert [row["id"] for row in underscore.json()["data"]] == [literal.json()["data"]["id"]]


def test_quick_reply_cursor_is_filter_bound(
    client,
    quick_reply_setup,
):
    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    created = []
    for index in range(3):
        response = _create(
            client,
            actor,
            title=f"Cursor 话术 {index}",
            idempotency_key=f"cursor-create-key-{index}",
        )
        assert response.status_code == 201
        created.append(response.json()["data"])

    first = client.get(
        "/api/v1/quick-replies",
        params={"q": "Cursor", "limit": 1},
        headers=ORIGIN,
    )
    assert first.status_code == 200
    cursor = first.json()["page"]["next_cursor"]
    assert cursor

    second = client.get(
        "/api/v1/quick-replies",
        params={"q": "Cursor", "limit": 1, "cursor": cursor},
        headers=ORIGIN,
    )
    changed_query = client.get(
        "/api/v1/quick-replies",
        params={"q": "Different", "limit": 1, "cursor": cursor},
        headers=ORIGIN,
    )
    changed_enabled = client.get(
        "/api/v1/quick-replies",
        params={"q": "Cursor", "enabled": "false", "limit": 1, "cursor": cursor},
        headers=ORIGIN,
    )
    changed_org = client.get(
        "/api/v1/quick-replies",
        params={
            "q": "Cursor",
            "organization_id": quick_reply_setup["org_a"]["id"],
            "limit": 1,
            "cursor": cursor,
        },
        headers=ORIGIN,
    )
    malformed = [
        client.get(
            "/api/v1/quick-replies",
            params={"q": "Cursor", "limit": 1, "cursor": value},
            headers=ORIGIN,
        )
        for value in ("not-a-cursor", "游标")
    ]
    assert second.status_code == 200
    assert second.json()["data"][0]["id"] != created[0]["id"]
    for response in (
        changed_query,
        changed_enabled,
        changed_org,
        *malformed,
    ):
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "INVALID_REQUEST"

    disabled = client.delete(
        f"/api/v1/quick-replies/{created[0]['id']}",
        headers=_headers(actor["csrf"], version=created[0]["version"]),
    )
    stale_anchor = client.get(
        "/api/v1/quick-replies",
        params={"q": "Cursor", "enabled": "true", "limit": 1, "cursor": cursor},
        headers=ORIGIN,
    )
    assert disabled.status_code == 204
    assert stale_anchor.status_code == 400


def test_quick_reply_openapi_is_m_only_and_declares_preconditions():
    schema = create_app(Settings(app_env="test")).openapi()
    collection = schema["paths"]["/api/v1/quick-replies"]
    detail = schema["paths"]["/api/v1/quick-replies/{id}"]
    for operation in (
        collection["get"],
        collection["post"],
        detail["get"],
        detail["patch"],
        detail["delete"],
    ):
        assert operation["security"] == [{"M": []}]
    post_parameters = {
        parameter["name"] for parameter in collection["post"].get("parameters", [])
    }
    patch_parameters = {
        parameter["name"] for parameter in detail["patch"].get("parameters", [])
    }
    delete_parameters = {
        parameter["name"] for parameter in detail["delete"].get("parameters", [])
    }
    assert "Idempotency-Key" in post_parameters
    assert "If-Match" in patch_parameters
    assert "If-Match" in delete_parameters


def test_disable_quick_reply_without_if_match_is_428(client, quick_reply_setup):
    """DELETE /quick-replies/{id} 缺 If-Match → 428；带正确版本 → 204。

    同文件里已有一条用元组比较 `(...) == (428, 409, 204, 204)` 的断言，
    静态扫描器只认 `X.status_code == <常量>`，看不到它；这条写给扫描器与读者。
    """

    actor = quick_reply_setup["switch"](quick_reply_setup["actors"]["writer_a"])
    created = _create(
        client,
        actor,
        organization_id=quick_reply_setup["org_a"]["id"],
        idempotency_key="delete-428-create",
    ).json()["data"]
    path = f"/api/v1/quick-replies/{created['id']}"

    missing = client.delete(path, headers=_headers(actor["csrf"]))
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    disabled = client.delete(path, headers=_headers(actor["csrf"], version=created["version"]))
    assert disabled.status_code != 428, disabled.text
    assert disabled.status_code == 204, disabled.text
