"""F11.01 local content preset API behavior."""

import uuid

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.campaigns.models import Campaign
from app.modules.content_presets.models import ContentPreset
from app.modules.message_templates.models import MessageTemplate

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, *, version: int | None = None) -> dict[str, str]:
    headers = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _payload(name: str = "Welcome preset") -> dict:
    return {
        "name": name,
        "body": "Hello {{first_name}}, welcome.",
        "locale": "zh-CN",
        "variable_keys": ["first_name"],
    }


def test_content_preset_crud_version_archive_and_tenant_scope(
    client,
    campaign_setup,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    created = client.post(
        "/api/v1/content-presets",
        json=_payload(),
        headers=_headers(editor),
    )
    assert created.status_code == 201, created.text
    preset = created.json()["data"]
    assert preset["version"] == 1
    assert preset["enabled"] is True
    assert preset["provider_approved"] is False
    assert preset["variable_keys"] == ["first_name"]

    listed = client.get("/api/v1/content-presets?q=Welcome", headers=ORIGIN)
    assert listed.status_code == 200
    assert listed.headers["Cache-Control"] == "private, no-store"
    assert [row["id"] for row in listed.json()["data"]] == [preset["id"]]

    updated = client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"body": "Hi {{first_name}}, updated.", "variable_keys": ["first_name"]},
        headers=_headers(editor, version=1),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["version"] == 2
    assert updated.json()["data"]["body"] == "Hi {{first_name}}, updated."

    stale = client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"name": "Stale"},
        headers=_headers(editor, version=1),
    )
    assert stale.status_code == 409

    archived = client.delete(
        f"/api/v1/content-presets/{preset['id']}",
        headers=_headers(editor),
    )
    assert archived.status_code == 204
    replay = client.delete(
        f"/api/v1/content-presets/{preset['id']}",
        headers=_headers(editor),
    )
    assert replay.status_code == 204
    detail = client.get(
        f"/api/v1/content-presets/{preset['id']}",
        headers=ORIGIN,
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["enabled"] is False

    other_editor = campaign_setup["switch"](campaign_setup["other_editor"])
    assert client.get(
        f"/api/v1/content-presets/{preset['id']}",
        headers=ORIGIN,
    ).status_code == 404
    assert client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"name": "Cross tenant"},
        headers=_headers(other_editor, version=2),
    ).status_code == 404
    assert client.delete(
        f"/api/v1/content-presets/{preset['id']}",
        headers=_headers(other_editor),
    ).status_code == 404


def test_content_preset_rejects_duplicate_invalid_and_media_inputs(
    client,
    campaign_setup,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    assert client.post(
        "/api/v1/content-presets",
        json=_payload(),
        headers=_headers(editor),
    ).status_code == 201
    duplicate = client.post(
        "/api/v1/content-presets",
        json=_payload(),
        headers=_headers(editor),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "NAME_CONFLICT"

    for bad in (
        {**_payload("Empty"), "body": ""},
        {**_payload("Malformed"), "body": "Hello {{first_name"},
        {**_payload("Undeclared"), "variable_keys": []},
        {
            **_payload("Duplicate keys"),
            "variable_keys": ["first_name", "first_name"],
        },
        {
            **_payload("Too many keys"),
            "body": " ".join(f"{{{{v{index}}}}}" for index in range(21)),
            "variable_keys": [f"v{index}" for index in range(21)],
        },
        {**_payload("URL"), "media_url": "https://example.test/a.png"},
    ):
        response = client.post(
            "/api/v1/content-presets",
            json=bad,
            headers=_headers(editor),
        )
        assert response.status_code == 422, (bad, response.text)

    # F11.01-C：media_file_id 是受支持字段，未知文件改为同形 404（不再算非法输入）。
    unknown_media = client.post(
        "/api/v1/content-presets",
        json={**_payload("Media"), "media_file_id": str(uuid.uuid4())},
        headers=_headers(editor),
    )
    assert unknown_media.status_code == 404, unknown_media.text
    assert unknown_media.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    no_csrf = client.post(
        "/api/v1/content-presets",
        json=_payload("No CSRF"),
        headers=ORIGIN,
    )
    assert no_csrf.status_code == 403

    preset = client.post(
        "/api/v1/content-presets",
        json=_payload("Patch target"),
        headers=_headers(editor),
    ).json()["data"]
    for field, value in (
        ("file_id", str(uuid.uuid4())),
        ("media_url", "https://example.test/a.png"),
    ):
        patched = client.patch(
            f"/api/v1/content-presets/{preset['id']}",
            json={field: value},
            headers=_headers(editor, version=1),
        )
        assert patched.status_code == 422, (field, patched.text)

    # F11.01-C：PATCH 未知名 media_file_id 同样是同形 404。
    patched_media = client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"media_file_id": str(uuid.uuid4())},
        headers=_headers(editor, version=1),
    )
    assert patched_media.status_code == 404, patched_media.text


def test_content_preset_requires_edit_permission(client, campaign_setup):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    preset = _create_preset(client, editor, name="Permission target")
    reader = campaign_setup["switch"](campaign_setup["reader"])
    denied = client.get("/api/v1/content-presets", headers=ORIGIN)
    assert denied.status_code == 403
    assert client.post(
        "/api/v1/content-presets",
        json=_payload("Reader create"),
        headers=ORIGIN,
    ).status_code == 403
    assert client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"name": "Reader patch"},
        headers=_headers(reader, version=1),
    ).status_code == 403
    assert client.delete(
        f"/api/v1/content-presets/{preset['id']}",
        headers=_headers(reader),
    ).status_code == 403


def test_content_preset_patch_creates_no_send_or_provider_effects(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    preset = client.post(
        "/api/v1/content-presets",
        json=_payload(),
        headers=_headers(editor),
    ).json()["data"]
    client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"body": "Updated {{first_name}}"},
        headers=_headers(editor, version=1),
    )
    with db_engine.connect() as connection:
        counts = connection.execute(
            text(
                "SELECT "
                "(SELECT COUNT(*) FROM messages) AS messages, "
                "(SELECT COUNT(*) FROM delivery_attempts) AS deliveries, "
                "(SELECT COUNT(*) FROM quota_reservations) AS quotas, "
                "(SELECT COUNT(*) FROM job_runs) AS jobs"
            )
        ).mappings().one()
    assert dict(counts) == {
        "messages": 0,
        "deliveries": 0,
        "quotas": 0,
        "jobs": 0,
    }


def test_content_preset_name_is_tenant_scoped(db_engine, client, campaign_setup):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    assert client.post(
        "/api/v1/content-presets",
        json=_payload("A only"),
        headers=_headers(editor),
    ).status_code == 201
    other_editor = campaign_setup["switch"](campaign_setup["other_editor"])
    assert client.post(
        "/api/v1/content-presets",
        json=_payload("A only"),
        headers=_headers(other_editor),
    ).status_code == 201
    with Session(db_engine) as session:
        rows = list(session.execute(select(ContentPreset)).scalars())
    assert len(rows) == 2
    assert {row.name for row in rows} == {"A only"}
    assert len({row.tenant_id for row in rows}) == 2


def _create_preset(client, actor, *, name: str = "Campaign preset") -> dict:
    response = client.post(
        "/api/v1/content-presets",
        json=_payload(name),
        headers=_headers(actor),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_campaign_keeps_fixed_content_preset_snapshot(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    preset = _create_preset(client, editor)
    created = client.post(
        "/api/v1/campaigns",
        json={
            "name": "Preset campaign",
            "connection_id": campaign_setup["connection_id"],
            "message_template_id": campaign_setup["approved_template"],
            "locale": "zh-CN",
            "variable_bindings": {
                "first_name": {
                    "source": "recipient.variables.first_name",
                }
            },
            "recipient_filter": {"tags": ["vip"]},
            "content_preset_id": preset["id"],
            "content_preset_version": preset["version"],
        },
        headers={
            **_headers(editor),
            "Idempotency-Key": "content-preset-campaign-create",
        },
    )
    assert created.status_code == 201, created.text
    campaign = created.json()["data"]
    assert campaign["content_preset_id"] == preset["id"]
    assert campaign["content_preset_version"] == 1

    updated = client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"body": "Version two {{first_name}}"},
        headers=_headers(editor, version=1),
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["version"] == 2

    current = client.get(f"/api/v1/campaigns/{campaign['id']}", headers=ORIGIN)
    assert current.json()["data"]["content_preset_version"] == 1
    assert current.json()["data"]["content_preset_snapshot"] == {
        "id": preset["id"],
        "version": 1,
        "name": "Campaign preset",
        "body": "Hello {{first_name}}, welcome.",
        "locale": "zh-CN",
        "variable_keys": ["first_name"],
        # F11.01-C：快照恒返该键；旧/无媒体快照为 null。
        "media_file_id": None,
    }
    with Session(db_engine) as session:
        row = session.get(Campaign, (campaign_setup["tenant"]["id"], campaign["id"]))
        assert row is not None
        assert row.content["content_preset"] == {
            "id": preset["id"],
            "version": 1,
            "name": "Campaign preset",
            "body": "Hello {{first_name}}, welcome.",
            "locale": "zh-CN",
            "variable_keys": ["first_name"],
            "media_file_id": None,
        }

    archived = client.delete(
        f"/api/v1/content-presets/{preset['id']}",
        headers=_headers(editor),
    )
    assert archived.status_code == 204
    unchanged_reference = client.patch(
        f"/api/v1/campaigns/{campaign['id']}",
        json={
            "name": "Preset campaign renamed",
            "content_preset_id": preset["id"],
            "content_preset_version": 1,
        },
        headers=_headers(editor, version=1),
    )
    assert unchanged_reference.status_code == 200, unchanged_reference.text

    archived_new = client.post(
        "/api/v1/campaigns",
        json={
            "name": "Archived preset campaign",
            "connection_id": campaign_setup["connection_id"],
            "message_template_id": campaign_setup["approved_template"],
            "locale": "zh-CN",
            "variable_bindings": {
                "first_name": {
                    "source": "recipient.variables.first_name",
                }
            },
            "recipient_filter": {"tags": ["vip"]},
            "content_preset_id": preset["id"],
            "content_preset_version": 1,
        },
        headers={
            **_headers(editor),
            "Idempotency-Key": "content-preset-campaign-archived",
        },
    )
    assert archived_new.status_code == 422


def test_campaign_content_preset_pair_and_tenant_validation(
    client,
    campaign_setup,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    base = {
        "name": "Preset validation",
        "connection_id": campaign_setup["connection_id"],
        "message_template_id": campaign_setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {
                "source": "recipient.variables.first_name",
            }
        },
        "recipient_filter": {"tags": ["vip"]},
    }
    partial = client.post(
        "/api/v1/campaigns",
        json={**base, "content_preset_id": str(uuid.uuid4())},
        headers={
            **_headers(editor),
            "Idempotency-Key": "content-preset-campaign-partial",
        },
    )
    assert partial.status_code == 422

    other = campaign_setup["switch"](campaign_setup["other_editor"])
    other_preset = _create_preset(client, other, name="Other tenant preset")
    editor = campaign_setup["switch"](campaign_setup["editor"])
    cross_tenant = client.post(
        "/api/v1/campaigns",
        json={
            **base,
            "content_preset_id": other_preset["id"],
            "content_preset_version": 1,
        },
        headers={
            **_headers(editor),
            "Idempotency-Key": "content-preset-campaign-cross-tenant",
        },
    )
    assert cross_tenant.status_code == 404


def test_campaign_without_preset_ignores_template_content_preset_key(
    client,
    campaign_setup,
    db_engine,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    with Session(db_engine) as session:
        template = session.get(
            MessageTemplate,
            (
                campaign_setup["tenant"]["id"],
                campaign_setup["approved_template"],
            ),
        )
        assert template is not None
        template.body_schema = {
            "variables": {},
            "content_preset": {
                "id": str(uuid.uuid4()),
                "version": 99,
                "name": "Template claim",
                "body": "Not a preset",
                "locale": "zh-CN",
                "variable_keys": [],
            },
        }
        session.commit()

    created = client.post(
        "/api/v1/campaigns",
        json={
            "name": "Template key campaign",
            "connection_id": campaign_setup["connection_id"],
            "message_template_id": campaign_setup["approved_template"],
            "locale": "zh-CN",
            "variable_bindings": {},
            "recipient_filter": {"tags": ["vip"]},
        },
        headers={
            **_headers(editor),
            "Idempotency-Key": "template-content-preset-key",
        },
    )
    assert created.status_code == 201, created.text
    campaign = created.json()["data"]
    assert campaign["content_preset_id"] is None
    assert campaign["content_preset_version"] is None
    assert campaign["content_preset_snapshot"] is None

    current = client.get(f"/api/v1/campaigns/{campaign['id']}", headers=ORIGIN)
    assert current.status_code == 200, current.text
    assert current.json()["data"]["content_preset_snapshot"] is None


def test_content_preset_variable_key_order_is_not_part_of_contract(
    client,
    campaign_setup,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    response = client.post(
        "/api/v1/content-presets",
        json={
            "name": "Order independent",
            "body": "{{first_name}} {{last_name}}",
            "locale": "zh-CN",
            "variable_keys": ["last_name", "first_name"],
        },
        headers=_headers(editor),
    )
    assert response.status_code == 201, response.text


def test_content_preset_list_filters_enabled_and_normalizes_blank_q(
    client,
    campaign_setup,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    enabled = _create_preset(client, editor, name="Filter Enabled")
    archived = _create_preset(client, editor, name="Filter Archived")
    assert client.delete(
        f"/api/v1/content-presets/{archived['id']}",
        headers=_headers(editor),
    ).status_code == 204

    only_enabled = client.get("/api/v1/content-presets?enabled=true", headers=ORIGIN)
    assert only_enabled.status_code == 200
    assert [row["id"] for row in only_enabled.json()["data"]] == [enabled["id"]]

    only_archived = client.get("/api/v1/content-presets?enabled=false", headers=ORIGIN)
    assert only_archived.status_code == 200
    assert [row["id"] for row in only_archived.json()["data"]] == [archived["id"]]

    # q 两端空白先 strip 再匹配：不 strip 时 LIKE '%  Filter Archived  %' 一条都不命中。
    padded = client.get(
        "/api/v1/content-presets",
        params={"q": "  Filter Archived  "},
        headers=ORIGIN,
    )
    assert padded.status_code == 200
    assert [row["id"] for row in padded.json()["data"]] == [archived["id"]]

    # 纯空白 q 归一成 None：不回落到任何 name 过滤，两条都要在。
    blank = client.get("/api/v1/content-presets", params={"q": "   "}, headers=ORIGIN)
    assert blank.status_code == 200
    assert {row["id"] for row in blank.json()["data"]} == {enabled["id"], archived["id"]}


def test_content_preset_patch_rejects_archived_and_duplicate_name(
    client,
    campaign_setup,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    archived = _create_preset(client, editor, name="Patch Archived")
    assert client.delete(
        f"/api/v1/content-presets/{archived['id']}",
        headers=_headers(editor),
    ).status_code == 204

    reject_archived = client.patch(
        f"/api/v1/content-presets/{archived['id']}",
        json={"body": "Archived {{first_name}}", "variable_keys": ["first_name"]},
        headers=_headers(editor, version=1),
    )
    assert reject_archived.status_code == 409, reject_archived.text
    assert reject_archived.json()["error"]["code"] == "STATE_CONFLICT"

    first = _create_preset(client, editor, name="Name Taken")
    second = _create_preset(client, editor, name="Name Free")
    taken = client.patch(
        f"/api/v1/content-presets/{second['id']}",
        json={"name": first["name"]},
        headers=_headers(editor, version=1),
    )
    assert taken.status_code == 409, taken.text
    assert taken.json()["error"]["code"] == "NAME_CONFLICT"


def test_content_preset_patch_rejects_empty_body_and_explicit_null(
    client,
    campaign_setup,
):
    editor = campaign_setup["switch"](campaign_setup["editor"])
    preset = _create_preset(client, editor, name="Patch Schema Guards")
    url = f"/api/v1/content-presets/{preset['id']}"

    empty = client.patch(url, json={}, headers=_headers(editor, version=1))
    assert empty.status_code == 422, empty.text

    for field in ("name", "body", "locale", "variable_keys"):
        nulled = client.patch(
            url,
            json={field: None},
            headers=_headers(editor, version=1),
        )
        assert nulled.status_code == 422, (field, nulled.text)

    # 被拒的 PATCH 不能推进版本：仍是 1，且正文未变。
    current = client.get(url, headers=ORIGIN)
    assert current.status_code == 200
    assert current.json()["data"]["version"] == 1
    assert current.json()["data"]["body"] == preset["body"]


def test_content_preset_requires_member_identity_in_session(
    client,
    campaign_setup,
    monkeypatch,
):
    """api.py 的 member 缺失守卫：会话有效但 actor 里没有 member 时必须 401。"""

    from app.modules.content_presets import api as preset_api

    campaign_setup["switch"](campaign_setup["editor"])
    original = preset_api._actor

    def actor_without_member(request):
        view, session_id = original(request)
        stripped = {key: value for key, value in view.items() if key != "member"}
        assert "member" not in stripped
        return stripped, session_id

    monkeypatch.setattr(preset_api, "_actor", actor_without_member)
    denied = client.get("/api/v1/content-presets", headers=ORIGIN)
    assert denied.status_code == 401, denied.text
    assert denied.json()["error"]["code"] == "AUTH_REQUIRED"


def test_content_presets_rejects_invalid_variable_key_format(client, campaign_setup):
    """schemas.py 的 key 格式守卫：非法格式必须以「invalid key」报出，不能落到
    service 的「必须与正文占位符完全一致」那条更宽的失败路径上。"""

    editor = campaign_setup["switch"](campaign_setup["editor"])
    response = client.post(
        "/api/v1/content-presets",
        json={
            "name": "Bad key format",
            "body": "hello",
            "locale": "zh-CN",
            "variable_keys": ["Bad-Key"],
        },
        headers=_headers(editor),
    )
    assert response.status_code == 422, response.text
    assert "invalid key" in response.text, response.text


def test_patch_preset_without_if_match_is_428(client, campaign_setup):
    """PATCH /content-presets/{id} 缺 If-Match → 428；带正确版本则不是 428。"""

    editor = campaign_setup["switch"](campaign_setup["editor"])
    preset = _create_preset(client, editor)
    path = f"/api/v1/content-presets/{preset['id']}"

    missing = client.patch(path, json={"name": "缺头改名"}, headers=_headers(editor))
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.patch(
        path,
        json={"name": "带头改名"},
        headers=_headers(editor, version=preset["version"]),
    )
    assert with_version.status_code != 428, with_version.text
    assert with_version.json()["data"]["name"] == "带头改名"
