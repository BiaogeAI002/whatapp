"""AC11.01C 活动媒体独立验收（QA2）：真实 HTTP + 真实 MySQL + 真实派发/worker。

契约：docs/api/API-CONTRACT.md 的 API11 F11.01-C 段。
不引用作者的 test_f11_01c_media.py；本文件自造文件/联系人/预设/活动，
用真实 schedule → dispatch → outbound 链路对账，adapter 只做记录。
"""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations.providers.base import ProviderSendResult
from app.modules.campaigns import dispatch
from app.modules.campaigns.models import Campaign, CampaignRecipient
from app.modules.campaigns.validation import process_next_campaign_validation
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.contacts.models import ConsentEvent
from app.modules.content_presets.models import ContentPreset
from app.modules.conversations import outbound
from app.modules.conversations.models import Contact, Message, QuotaBucket
from app.modules.files.models import FileRecord
from app.modules.identity.models import JobRun

ORIGIN = {"Origin": "http://testserver"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _settings() -> Settings:
    return Settings(app_env="test")


def _headers(actor: dict, *, version: int | None = None, idem: str | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        value["If-Match"] = f'"{version}"'
    if idem is not None:
        value["Idempotency-Key"] = idem
    return value


def _add_media_file(
    client,
    db_engine,
    *,
    tenant_id: str,
    status: str = "ready",
    mime: str = "image/png",
    purpose: str = "message_attachment",
    size_bytes: int | None = None,
    created_by: str | None = None,
) -> str:
    file_id = str(uuid.uuid4())
    content = b"\x89PNG\r\n\x1a\nqa-ac1101c-media"
    storage_key = f"tenants/{tenant_id}/quarantine/{file_id}"
    path = Path(client.app.state.settings.files_private_dir) / storage_key
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(content)
    now = _now()
    with Session(db_engine) as session:
        session.add(
            FileRecord(
                tenant_id=tenant_id,
                id=file_id,
                purpose=purpose,
                storage_key=storage_key,
                filename="qa-media.png",
                declared_mime=mime,
                detected_mime=mime,
                size_bytes=size_bytes if size_bytes is not None else len(content),
                sha256="0" * 64,
                status=status,
                upload_token_hash=None,
                upload_expires_at=None,
                uploaded_at=now,
                expires_at=None,
                scan_engine="test",
                scan_checked_at=now,
                error_code=None,
                created_by=created_by,
                created_at=now,
                updated_at=now,
                version=1,
            )
        )
        session.commit()
    return file_id


def _set_capabilities(db_engine, setup: dict, **capabilities: str) -> None:
    tenant_id = setup["tenant"]["id"]
    with Session(db_engine) as session:
        connection = session.get(BusinessConnection, (tenant_id, setup["connection_id"]))
        provider = session.get(ProviderConfig, (tenant_id, connection.provider_config_id))
        provider.capabilities = {**provider.capabilities, **capabilities}
        session.commit()


def _seed_contacts(db_engine, setup: dict, names: tuple[str, ...]) -> dict[str, str]:
    tenant_id = setup["tenant"]["id"]
    now = _now()
    ids: dict[str, str] = {}
    with Session(db_engine) as session:
        for index, name in enumerate(names):
            contact_id = str(uuid.uuid4())
            ids[name] = contact_id
            session.add(
                Contact(
                    tenant_id=tenant_id,
                    id=contact_id,
                    display_name=name,
                    phone_e164=f"+1555{index:08d}",
                    suppressed=False,
                    tags=[],
                    source="synthetic",
                )
            )
            session.flush()  # consent_events 的外键要求联系人先落库
            session.add(
                ConsentEvent(
                    tenant_id=tenant_id,
                    id=str(uuid.uuid4()),
                    contact_id=contact_id,
                    channel="whatsapp",
                    purpose="marketing",
                    action="grant",
                    source="qa-ac1101c",
                    evidence_ref="qa-ac1101c",
                    policy_version="test-policy",
                    occurred_at=now - timedelta(minutes=2),
                )
            )
        session.add(
            QuotaBucket(
                tenant_id=tenant_id,
                metric="messages",
                period_start=now.replace(day=1, hour=0, minute=0, second=0, microsecond=0),
                limit=100,
                reserved=0,
                consumed=0,
            )
        )
        session.commit()
    return ids


def _prepare(db_engine, setup: dict) -> None:
    tenant_id = setup["tenant"]["id"]
    schema = {
        "variables": {"first_name": {"required": False}},
        "send_v1": {
            "category": "marketing",
            "component": "body_text",
            "parameters": [{"key": "first_name", "required": False}],
        },
    }
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE message_templates SET body_schema=:schema "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"schema": json.dumps(schema), "tenant": tenant_id, "id": setup["approved_template"]},
        )
    _set_capabilities(
        db_engine,
        setup,
        messaging="supported",
        send_template="supported",
        send_media="supported",
    )


def _create_preset(
    client,
    actor: dict,
    *,
    file_id: str | None,
    body: str = "你好 {{first_name}}，请查收图片",
    name: str | None = None,
) -> dict:
    response = client.post(
        "/api/v1/content-presets",
        json={
            "name": name or f"QA媒体预设-{uuid.uuid4().hex[:8]}",
            "body": body,
            "locale": "zh-CN",
            "variable_keys": ["first_name"],
            "media_file_id": file_id,
        },
        headers=_headers(actor),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _create_campaign(
    client,
    setup: dict,
    actor: dict,
    *,
    preset: dict | None,
    contact_ids: list[str],
    name: str = "QA AC11.01C 媒体活动",
) -> dict:
    payload = {
        "name": name,
        "connection_id": setup["connection_id"],
        "message_template_id": setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {"source": "recipient.display_name", "fallback": "customer"}
        },
        "recipient_filter": {"contact_ids": contact_ids},
    }
    if preset is not None:
        payload["content_preset_id"] = preset["id"]
        payload["content_preset_version"] = preset["version"]
    response = client.post(
        "/api/v1/campaigns",
        json=payload,
        headers=_headers(actor, idem=f"qa-ac1101c-{uuid.uuid4()}"),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _validate_and_token(client, setup: dict, actor: dict, campaign: dict) -> tuple[dict, str]:
    response = client.post(
        f"/api/v1/campaigns/{campaign['id']}/validate",
        headers=_headers(actor, version=campaign["version"], idem=f"qa-val-{uuid.uuid4()}"),
    )
    assert response.status_code == 202, response.text
    assert process_next_campaign_validation() is True
    job = client.get(f"/api/v1/jobs/{response.json()['data']['id']}", headers=ORIGIN).json()["data"]
    assert job["status"] == "succeeded", job
    view = client.get(job["result_resource"]["url"], headers=ORIGIN).json()["data"]
    return view, view["validation_token"]


def _schedule(client, actor: dict, campaign: dict, token: str):
    scheduled_at = (_now() - timedelta(minutes=1)).isoformat() + "Z"
    return client.post(
        f"/api/v1/campaigns/{campaign['id']}/schedule",
        json={"validation_token": token, "scheduled_at": scheduled_at},
        headers=_headers(actor, version=campaign["version"]),
    )


def _scheduled_media_campaign(client, db_engine, setup: dict, actor: dict, file_id: str, contacts):
    preset = _create_preset(client, actor, file_id=file_id)
    campaign = _create_campaign(
        client, setup, actor, preset=preset, contact_ids=list(contacts.values())
    )
    _, token = _validate_and_token(client, setup, actor, campaign)
    scheduled = _schedule(client, actor, campaign, token)
    assert scheduled.status_code == 200, scheduled.text
    return campaign["id"], preset


def _campaign_messages(db_engine, tenant_id: str, campaign_id: str) -> list[Message]:
    with Session(db_engine) as session:
        return list(
            session.execute(
                select(Message).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_type == "campaign_dispatch",
                    Message.business_basis_id == campaign_id,
                )
            ).scalars()
        )


def _campaign_row(db_engine, tenant_id: str, campaign_id: str) -> Campaign:
    with Session(db_engine) as session:
        return session.get(Campaign, (tenant_id, campaign_id))


class RecordingAdapter:
    """记录所有出网调用；media 成功返回 accepted，text/template 视为降级直接失败。"""

    def __init__(self) -> None:
        self.media_calls: list[tuple] = []
        self.text_calls: list[tuple] = []
        self.template_calls: list[tuple] = []

    def send_media(self, external_id, recipient, media):
        self.media_calls.append((external_id, recipient, media))
        return ProviderSendResult(
            external_message_id=f"wamid.qa-ac1101c-{uuid.uuid4().hex[:10]}",
            status="PENDING",
        )

    def send_text(self, external_id, recipient, body):
        self.text_calls.append((external_id, recipient, body))
        raise AssertionError("媒体活动不得降级为 text")

    def send_template(self, external_id, recipient, template):
        self.template_calls.append((external_id, recipient, template))
        raise AssertionError("媒体活动不得降级为 template")


def _drain_outbound(adapter: RecordingAdapter, *, limit: int = 20) -> None:
    for _ in range(limit):
        if not outbound.process_next_outbound(settings=_settings(), adapter=adapter):
            break


def test_dispatch_materializes_media_with_rendered_captions(campaign_setup, client, db_engine):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    _prepare(db_engine, setup)
    file_id = _add_media_file(
        client, db_engine, tenant_id=tenant_id, created_by=setup["editor"]["id"]
    )
    contacts = _seed_contacts(db_engine, setup, ("Alice", "Bob", "Cara"))
    actor = setup["switch"](setup["editor"])

    campaign_id, preset = _scheduled_media_campaign(
        client, db_engine, setup, actor, file_id, contacts
    )
    assert dispatch.process_next_dispatch(_settings()) is True

    messages = _campaign_messages(db_engine, tenant_id, campaign_id)
    assert len(messages) == 3
    captions = sorted(message.caption for message in messages)
    expected = sorted(
        f"你好 {name}，请查收图片" for name in ("Alice", "Bob", "Cara")
    )
    assert captions == expected
    for message in messages:
        assert message.kind == "media"
        assert message.file_id == file_id
        assert message.status == "queued"
        assert message.purpose == "marketing"
        assert message.business_basis_type == "campaign_dispatch"
        assert message.message_template_id is None
        assert message.template_version is None
        assert message.locale is None
        assert message.variables_json is None
        assert message.body is None
        assert message.client_message_id is not None
    assert len({message.client_message_id for message in messages}) == 3

    # recipient.message_id 只由 CAS 写一次：回写齐全且一一对应。
    with Session(db_engine) as session:
        recipients = list(
            session.execute(
                select(CampaignRecipient).where(
                    CampaignRecipient.tenant_id == tenant_id,
                    CampaignRecipient.campaign_id == campaign_id,
                )
            ).scalars()
        )
        assert len(recipients) == 3
        assert all(recipient.message_id is not None for recipient in recipients)
        assert {recipient.message_id for recipient in recipients} == {
            message.id for message in messages
        }

    # 重放同一 Job：不新增消息、不重写 message_id。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET status='pending', next_retry_at=NOW(6), lease_until=NULL "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-','')) "
                "AND kind='campaign_dispatch'"
            ),
            {"tenant": tenant_id, "id": campaign_id},
        )
    dispatch.process_next_dispatch(_settings())
    replay = _campaign_messages(db_engine, tenant_id, campaign_id)
    assert len(replay) == 3
    assert len({message.client_message_id for message in replay}) == 3

    template_fields_null = all(
        message.message_template_id is None
        and message.template_version is None
        and message.locale is None
        and message.variables_json is None
        for message in messages
    )
    print(
        "PROBE media_dispatch "
        f"messages={len(messages)} kinds={sorted({m.kind for m in messages})} "
        f"file_id_match={all(m.file_id == file_id for m in messages)} "
        f"template_fields_null={template_fields_null} "
        f"captions={captions} replay_total={len(replay)} "
        f"preset_media={preset['media_file_id'] == file_id}"
    )


def test_schedule_media_capability_gate_and_non_media_control(campaign_setup, client, db_engine):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    _prepare(db_engine, setup)
    file_id = _add_media_file(
        client, db_engine, tenant_id=tenant_id, created_by=setup["editor"]["id"]
    )
    contacts = _seed_contacts(db_engine, setup, ("Alice",))
    actor = setup["switch"](setup["editor"])

    preset = _create_preset(client, actor, file_id=file_id)
    campaign = _create_campaign(
        client, setup, actor, preset=preset, contact_ids=list(contacts.values())
    )
    _, token = _validate_and_token(client, setup, actor, campaign)
    before = _campaign_row(db_engine, tenant_id, campaign["id"])
    with Session(db_engine) as session:
        jobs_before = session.scalar(
            select(func.count()).select_from(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.resource_id == campaign["id"],
                JobRun.kind == "campaign_dispatch",
            )
        )
        messages_before = session.scalar(
            select(func.count()).select_from(Message).where(
                Message.tenant_id == tenant_id,
                Message.business_basis_id == campaign["id"],
            )
        )

    for capability in ("unverified", "unsupported"):
        _set_capabilities(db_engine, setup, send_media=capability)
        response = _schedule(client, actor, campaign, token)
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "PROVIDER_CAPABILITY_UNSUPPORTED"
        after = _campaign_row(db_engine, tenant_id, campaign["id"])
        assert after.status == before.status
        assert after.version == before.version
        assert after.scheduled_at is None
        with Session(db_engine) as session:
            jobs_after = session.scalar(
                select(func.count()).select_from(JobRun).where(
                    JobRun.tenant_id == tenant_id,
                    JobRun.resource_id == campaign["id"],
                    JobRun.kind == "campaign_dispatch",
                )
            )
            messages_after = session.scalar(
                select(func.count()).select_from(Message).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_id == campaign["id"],
                )
            )
        assert (jobs_after, messages_after) == (jobs_before, messages_before) == (0, 0)

    # 对照：非媒体活动在 send_media=unsupported 下仍能排期，证明是媒体闸不是全线拒绝。
    plain = _create_campaign(
        client, setup, actor, preset=None, contact_ids=list(contacts.values()), name="QA 非媒体对照"
    )
    _, plain_token = _validate_and_token(client, setup, actor, plain)
    plain_scheduled = _schedule(client, actor, plain, plain_token)
    assert plain_scheduled.status_code == 200, plain_scheduled.text
    assert plain_scheduled.json()["data"]["status"] == "scheduled"

    print(
        "PROBE schedule_gate media_409=PROVIDER_CAPABILITY_UNSUPPORTED "
        f"capabilities=[unverified,unsupported] job_rows={jobs_after} message_rows={messages_after} "
        f"campaign_unchanged=True plain_status={plain_scheduled.json()['data']['status']}"
    )


def test_worker_capability_flip_fails_without_downgrade(campaign_setup, client, db_engine):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    _prepare(db_engine, setup)
    file_id = _add_media_file(
        client, db_engine, tenant_id=tenant_id, created_by=setup["editor"]["id"]
    )
    contacts = _seed_contacts(db_engine, setup, ("Alice", "Bob"))
    actor = setup["switch"](setup["editor"])
    campaign_id, _ = _scheduled_media_campaign(
        client, db_engine, setup, actor, file_id, contacts
    )
    assert dispatch.process_next_dispatch(_settings()) is True
    assert len(_campaign_messages(db_engine, tenant_id, campaign_id)) == 2

    _set_capabilities(db_engine, setup, send_media="unverified")
    adapter = RecordingAdapter()
    _drain_outbound(adapter)

    messages = _campaign_messages(db_engine, tenant_id, campaign_id)
    assert len(messages) == 2
    assert all(message.kind == "media" for message in messages)
    assert all(message.status == "failed" for message in messages)
    assert {message.error_code for message in messages} == {"provider_capability_unsupported"}
    assert adapter.media_calls == [] and adapter.text_calls == [] and adapter.template_calls == []

    print(
        "PROBE worker_capability "
        f"statuses={sorted({m.status for m in messages})} "
        f"codes={sorted({str(m.error_code) for m in messages})} "
        f"kinds={sorted({m.kind for m in messages})} adapter_calls=0"
    )


def test_worker_deleted_file_fails_without_send(campaign_setup, client, db_engine):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    _prepare(db_engine, setup)
    file_id = _add_media_file(
        client, db_engine, tenant_id=tenant_id, created_by=setup["editor"]["id"]
    )
    contacts = _seed_contacts(db_engine, setup, ("Alice",))
    actor = setup["switch"](setup["editor"])
    campaign_id, _ = _scheduled_media_campaign(
        client, db_engine, setup, actor, file_id, contacts
    )
    assert dispatch.process_next_dispatch(_settings()) is True
    assert len(_campaign_messages(db_engine, tenant_id, campaign_id)) == 1

    with Session(db_engine) as session:
        file_row = session.get(FileRecord, (tenant_id, file_id))
        session.delete(file_row)
        session.commit()

    adapter = RecordingAdapter()
    _drain_outbound(adapter)
    messages = _campaign_messages(db_engine, tenant_id, campaign_id)
    assert len(messages) == 1
    assert messages[0].status == "failed"
    assert messages[0].error_code == "media_file_unavailable"
    assert messages[0].kind == "media"
    assert adapter.media_calls == [] and adapter.text_calls == [] and adapter.template_calls == []

    print(
        "PROBE worker_file_gone "
        f"status={messages[0].status} code={messages[0].error_code} "
        f"kind={messages[0].kind} adapter_calls=0"
    )


def test_dispatch_guard_blocks_capability_and_file_before_batch(campaign_setup, client, db_engine):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    _prepare(db_engine, setup)
    file_id = _add_media_file(
        client, db_engine, tenant_id=tenant_id, created_by=setup["editor"]["id"]
    )
    contacts = _seed_contacts(db_engine, setup, ("Alice",))
    actor = setup["switch"](setup["editor"])

    # 能力在 schedule 后被降级：批次直接 paused/retrying，零物化。
    campaign_id, _ = _scheduled_media_campaign(
        client, db_engine, setup, actor, file_id, contacts
    )
    _set_capabilities(db_engine, setup, send_media="unsupported")
    dispatch.process_next_dispatch(_settings())
    campaign = _campaign_row(db_engine, tenant_id, campaign_id)
    with Session(db_engine) as session:
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.resource_id == campaign_id,
                JobRun.kind == "campaign_dispatch",
            )
        ).scalar_one()
    assert campaign.status == "paused"
    assert job.status == "retrying"
    assert job.error_code == "CAMPAIGN_MEDIA_UNSUPPORTED"
    assert _campaign_messages(db_engine, tenant_id, campaign_id) == []

    # 文件在 schedule 后被删：同型 guard，原因码换成 CAMPAIGN_MEDIA_UNAVAILABLE。
    _set_capabilities(db_engine, setup, send_media="supported")
    file_two = _add_media_file(
        client, db_engine, tenant_id=tenant_id, created_by=setup["editor"]["id"]
    )
    campaign_two, _ = _scheduled_media_campaign(
        client, db_engine, setup, actor, file_two, contacts
    )
    with Session(db_engine) as session:
        session.delete(session.get(FileRecord, (tenant_id, file_two)))
        session.commit()
    dispatch.process_next_dispatch(_settings())
    campaign_two_row = _campaign_row(db_engine, tenant_id, campaign_two)
    with Session(db_engine) as session:
        job_two = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.resource_id == campaign_two,
                JobRun.kind == "campaign_dispatch",
            )
        ).scalar_one()
    assert campaign_two_row.status == "paused"
    assert job_two.status == "retrying"
    assert job_two.error_code == "CAMPAIGN_MEDIA_UNAVAILABLE"
    assert _campaign_messages(db_engine, tenant_id, campaign_two) == []

    print(
        "PROBE dispatch_guard "
        f"capability=({campaign.status},{job.status},{job.error_code}) "
        f"file=({campaign_two_row.status},{job_two.status},{job_two.error_code}) "
        "messages_materialized=0"
    )


def test_preset_media_write_entry_contract(campaign_setup, client, db_engine):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    _prepare(db_engine, setup)
    actor = setup["switch"](setup["editor"])
    file_id = _add_media_file(
        client, db_engine, tenant_id=tenant_id, created_by=setup["editor"]["id"]
    )

    def preset_count() -> int:
        with Session(db_engine) as session:
            return int(session.scalar(select(func.count()).select_from(ContentPreset)))

    # 未知 media_file_id → 404，且不落行。
    before = preset_count()
    unknown = client.post(
        "/api/v1/content-presets",
        json={
            "name": f"QA未知媒体-{uuid.uuid4().hex[:8]}",
            "body": "你好 {{first_name}}",
            "locale": "zh-CN",
            "variable_keys": ["first_name"],
            "media_file_id": str(uuid.uuid4()),
        },
        headers=_headers(actor),
    )
    assert unknown.status_code == 404, unknown.text
    assert unknown.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert preset_count() == before

    # body 边界：媒体 1–1024；1025 422。
    for body_text, expected in (
        ("x", 201),
        ("x" * 1024, 201),
        ("x" * 1025, 422),
        ("", 422),
    ):
        response = client.post(
            "/api/v1/content-presets",
            json={
                "name": f"QA边界-{uuid.uuid4().hex[:8]}",
                "body": body_text,
                "locale": "zh-CN",
                "variable_keys": [],
                "media_file_id": file_id,
            },
            headers=_headers(actor),
        )
        assert response.status_code == expected, (len(body_text), response.text)
        if expected == 201:
            assert response.json()["data"]["media_file_id"] == file_id

    # PATCH 三态：省略=不变、null=清除、UUID=设置。
    preset = _create_preset(client, actor, file_id=file_id, name=f"QA三态-{uuid.uuid4().hex[:8]}")
    other_file = _add_media_file(
        client, db_engine, tenant_id=tenant_id, created_by=setup["editor"]["id"]
    )
    omitted = client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"name": preset["name"] + "-改名"},
        headers=_headers(actor, version=preset["version"]),
    )
    assert omitted.status_code == 200, omitted.text
    assert omitted.json()["data"]["media_file_id"] == file_id
    version = omitted.json()["data"]["version"]

    swapped = client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"media_file_id": other_file},
        headers=_headers(actor, version=version),
    )
    assert swapped.status_code == 200, swapped.text
    assert swapped.json()["data"]["media_file_id"] == other_file
    version = swapped.json()["data"]["version"]

    cleared = client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"media_file_id": None, "body": "长正文 {{first_name}} " + "x" * 2000},
        headers=_headers(actor, version=version),
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["data"]["media_file_id"] is None
    assert cleared.json()["data"]["body"] == "长正文 {{first_name}} " + "x" * 2000

    # 重新设置媒体时正文超 1024 → 422（正文校验先于文件校验）。
    version = cleared.json()["data"]["version"]
    too_long = client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"media_file_id": other_file},
        headers=_headers(actor, version=version),
    )
    assert too_long.status_code == 422, too_long.text
    with Session(db_engine) as session:
        row = session.get(ContentPreset, (tenant_id, preset["id"]))
        assert row.version == version and row.media_file_id is None

    # 短正文预设上 PATCH 未知文件 → 404 且不写。
    short = _create_preset(
        client, actor, file_id=None, body="短 {{first_name}}",
        name=f"QA未知PATCH-{uuid.uuid4().hex[:8]}",
    )
    missing = client.patch(
        f"/api/v1/content-presets/{short['id']}",
        json={"media_file_id": str(uuid.uuid4())},
        headers=_headers(actor, version=short["version"]),
    )
    assert missing.status_code == 404, missing.text
    with Session(db_engine) as session:
        short_row = session.get(ContentPreset, (tenant_id, short["id"]))
        assert short_row.version == short["version"] and short_row.media_file_id is None

    print(
        "PROBE preset_entry unknown_create=404 boundary_1_1024_ok_1025_422 "
        "patch_omitted_kept patch_null_cleared patch_uuid_set "
        f"patch_oversize_body=422 patch_unknown=404 version_after={version}"
    )


def test_cross_tenant_media_file_404_and_zero_write(campaign_setup, client, db_engine):
    setup = campaign_setup
    tenant_id = setup["tenant"]["id"]
    other_tenant_id = setup["other_tenant"]["id"]
    _prepare(db_engine, setup)
    actor = setup["switch"](setup["editor"])
    other_file = _add_media_file(
        client, db_engine, tenant_id=other_tenant_id, created_by=setup["other_editor"]["id"]
    )

    with Session(db_engine) as session:
        before = int(session.scalar(select(func.count()).select_from(ContentPreset)))

    created = client.post(
        "/api/v1/content-presets",
        json={
            "name": f"QA跨租户-{uuid.uuid4().hex[:8]}",
            "body": "你好 {{first_name}}",
            "locale": "zh-CN",
            "variable_keys": ["first_name"],
            "media_file_id": other_file,
        },
        headers=_headers(actor),
    )
    assert created.status_code == 404, created.text
    assert created.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    own_file = _add_media_file(
        client, db_engine, tenant_id=tenant_id, created_by=setup["editor"]["id"]
    )
    preset = _create_preset(client, actor, file_id=own_file)
    patched = client.patch(
        f"/api/v1/content-presets/{preset['id']}",
        json={"media_file_id": other_file},
        headers=_headers(actor, version=preset["version"]),
    )
    assert patched.status_code == 404, patched.text

    with Session(db_engine) as session:
        after = int(session.scalar(select(func.count()).select_from(ContentPreset)))
        row = session.get(ContentPreset, (tenant_id, preset["id"]))
        assert after == before + 1  # 只多了自己合法创建的那一条
        assert row.media_file_id == own_file
        assert row.version == preset["version"]

    print(
        "PROBE cross_tenant post=404 patch=404 codes=RESOURCE_NOT_FOUND "
        f"preset_rows_delta={after - before} version_unchanged=True media_unchanged=True"
    )
