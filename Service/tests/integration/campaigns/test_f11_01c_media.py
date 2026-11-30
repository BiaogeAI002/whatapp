"""F11.01-C 活动媒体：预设 media_file_id、快照、media 派发与 fail-closed 闸。

真实库 + 真实 HTTP；派发/worker 走真实代码路径，adapter 用记录型替身证明
「没有降级、没有假 accepted、没有外发」。
"""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.campaigns import dispatch
from app.modules.campaigns.models import (
    Campaign,
    CampaignRecipient,
    CampaignValidation,
)
from app.modules.content_presets.models import ContentPreset
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations import outbound
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations.models import Contact, Message, QuotaBucket
from app.modules.files.models import FileRecord
from app.modules.identity.models import JobRun

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "campaign-password-123"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _headers(actor: dict, *, key: str | None = None, version: int | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if key is not None:
        value["Idempotency-Key"] = key
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def _add_media_file(
    client,
    db_engine,
    setup,
    *,
    status: str = "ready",
    mime: str = "image/png",
    purpose: str = "message_attachment",
    size_bytes: int | None = None,
    tenant_id: str | None = None,
) -> str:
    owner = tenant_id or setup["tenant"]["id"]
    file_id = str(uuid.uuid4())
    content = b"\x89PNG\r\n\x1a\nmedia"
    storage_key = f"tenants/{owner}/quarantine/{file_id}"
    path = Path(client.app.state.settings.files_private_dir) / storage_key
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(content)
    now = _now()
    upload_expires = now + timedelta(hours=1) if purpose != "message_attachment" else None
    with Session(db_engine) as session:
        session.add(
            FileRecord(
                tenant_id=owner,
                id=file_id,
                purpose=purpose,
                storage_key=storage_key,
                filename="photo.png",
                declared_mime=mime,
                detected_mime=mime,
                size_bytes=size_bytes if size_bytes is not None else len(content),
                sha256="0" * 64,
                status=status,
                upload_token_hash=None,
                upload_expires_at=upload_expires,
                uploaded_at=now,
                expires_at=None,
                scan_engine="test",
                scan_checked_at=now,
                error_code=None,
                created_by=(
                    setup["editor"]["id"] if owner == setup["tenant"]["id"] else None
                ),
                created_at=now,
                updated_at=now,
                version=1,
            )
        )
        session.commit()
    return file_id


def _set_send_media(db_engine, setup, value: str) -> None:
    tenant_id = setup["tenant"]["id"]
    with Session(db_engine) as session:
        connection = session.get(
            BusinessConnection, (tenant_id, setup["connection_id"])
        )
        provider = session.get(
            ProviderConfig, (tenant_id, connection.provider_config_id)
        )
        provider.capabilities = {**provider.capabilities, "send_media": value}
        session.commit()


def _seed_sendable_template(db_engine, setup) -> tuple[str, dict]:
    template_id = str(uuid.uuid4())
    now = _now()
    body_schema = {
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
                "INSERT INTO message_templates (tenant_id,id,created_at,updated_at,version,"
                "connection_id,external_id,name,locale,template_version,approval,body_schema) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:connection,'-','')),:external_id,'media-tpl','zh-CN',1,"
                "'approved',:schema)"
            ),
            {
                "tenant": setup["tenant"]["id"],
                "id": template_id,
                "now": now,
                "connection": setup["connection_id"],
                "external_id": f"ext-{uuid.uuid4().hex[:8]}",
                "schema": json.dumps(body_schema),
            },
        )
    return template_id, body_schema


def _seed_media_campaign(
    db_engine,
    setup,
    media_file_id: str,
    *,
    caption: str = "你好 {{first_name}}",
    recipients: tuple[str, ...] = ("Alice", "Bob"),
    send_media: str = "supported",
    with_file: bool = True,
) -> dict:
    """造一个已排期的媒体活动：模板 + 联系人 + eligible 收件人 + quota + Job。"""

    tenant_id = setup["tenant"]["id"]
    member_id = setup["editor"]["id"]
    campaign_id = str(uuid.uuid4())
    now = _now()
    template_id, template_body = _seed_sendable_template(db_engine, setup)
    contact_ids: list[str] = []
    if media_file_id and not with_file:
        with Session(db_engine) as session:
            session.execute(
                text(
                    "DELETE FROM files WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"tenant": tenant_id, "id": media_file_id},
            )
            session.commit()
    preset_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        session.add(
            ContentPreset(
                tenant_id=tenant_id,
                id=preset_id,
                name=f"媒体预设-{uuid.uuid4().hex[:8]}",
                body=caption,
                locale="zh-CN",
                variable_keys=["first_name"],
                media_file_id=media_file_id,
                enabled=True,
                created_by=member_id,
            )
        )
        session.flush()
        for name in recipients:
            contact_id = str(uuid.uuid4())
            contact_ids.append(contact_id)
            session.add(
                Contact(
                    tenant_id=tenant_id,
                    id=contact_id,
                    display_name=name,
                    phone_e164=f"+1555{uuid.uuid4().int % 10**8:08d}",
                    suppressed=False,
                    tags=[],
                    source="synthetic",
                )
            )
        session.flush()
        session.add(
            Campaign(
                tenant_id=tenant_id,
                id=campaign_id,
                connection_id=setup["connection_id"],
                message_template_id=template_id,
                created_by=member_id,
                authorized_by=member_id,
                name="媒体活动",
                locale="zh-CN",
                content={
                    "message_template": template_body,
                    "content_preset": {
                        "id": preset_id,
                        "version": 1,
                        "name": "媒体预设",
                        "body": caption,
                        "locale": "zh-CN",
                        "variable_keys": ["first_name"],
                        "media_file_id": media_file_id,
                    },
                },
                audience={},
                variable_bindings={
                    "first_name": {
                        "source": "recipient.display_name",
                        "fallback": "customer",
                    }
                },
                content_preset_id=preset_id,
                content_preset_version=1,
                config_hash=hashlib.sha256(b"media").hexdigest(),
                status="scheduled",
                scheduled_at=now,
                version=1,
            )
        )
        session.flush()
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
        for name, contact_id in zip(recipients, contact_ids):
            session.add(
                ConsentEvent(
                    tenant_id=tenant_id,
                    contact_id=contact_id,
                    channel="whatsapp",
                    purpose="marketing",
                    action="grant",
                    source="synthetic",
                    evidence_ref="media-fixture",
                    policy_version="campaign-media-v1",
                    occurred_at=now - timedelta(minutes=1),
                    created_at=now,
                    updated_at=now,
                    version=1,
                )
            )
            session.add(
                CampaignRecipient(
                    tenant_id=tenant_id,
                    campaign_id=campaign_id,
                    contact_id=contact_id,
                    step=1,
                    eligibility="eligible",
                    variable_snapshot={"first_name": name},
                    rendered_hash="a" * 64,
                )
            )
        session.add(
            JobRun(
                tenant_id=tenant_id,
                kind="campaign_dispatch",
                resource_type="campaign",
                resource_id=campaign_id,
                initiator_type="member",
                initiator_id=member_id,
                expected_resource_version=1,
                status="pending",
                processed=0,
                succeeded=0,
                failed=0,
                attempt=0,
                next_retry_at=now,
            )
        )
        session.commit()
    _set_send_media(db_engine, setup, send_media)
    return {"campaign_id": campaign_id, "contact_ids": contact_ids}


def _campaign_rows(db_engine, tenant_id: str, campaign_id: str):
    with Session(db_engine) as session:
        campaign = session.get(Campaign, (tenant_id, campaign_id))
        job = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.resource_id == campaign_id,
            )
        ).scalar_one()
        messages = list(
            session.execute(
                select(Message).where(
                    Message.tenant_id == tenant_id,
                    Message.business_basis_type == "campaign_dispatch",
                    Message.business_basis_id == campaign_id,
                )
            ).scalars()
        )
        return campaign, job, messages


class RecordingAdapter:
    """记录调用；任何 text/template 发送都算降级，直接判死。"""

    def __init__(self) -> None:
        self.media_calls: list[tuple[str, str, object]] = []
        self.text_calls: list[tuple[str, str, str]] = []
        self.template_calls: list[object] = []

    def send_text(self, external_id: str, recipient: str, text: str):
        self.text_calls.append((external_id, recipient, text))
        raise AssertionError("媒体消息不得降级为 text")

    def send_template(self, external_id: str, recipient: str, template):
        self.template_calls.append(template)
        raise AssertionError("媒体消息不得降级为 template")

    def send_media(self, external_id: str, recipient: str, media):
        from app.integrations.providers.base import ProviderSendResult

        self.media_calls.append((external_id, recipient, media))
        return ProviderSendResult(external_message_id=f"ext-{uuid.uuid4().hex[:8]}")


def test_preset_media_roundtrip_and_patch_semantics(campaign_setup, client, db_engine):
    setup = campaign_setup
    actor = setup["switch"](setup["editor"])
    _set_send_media(db_engine, setup, "supported")
    file_id = _add_media_file(client, db_engine, setup)
    other_file_id = _add_media_file(client, db_engine, setup)

    created = client.post(
        "/api/v1/content-presets",
        json={
            "name": "带媒体预设",
            "body": "你好 {{first_name}}",
            "locale": "zh-CN",
            "variable_keys": ["first_name"],
            "media_file_id": file_id,
        },
        headers=_headers(actor),
    )
    assert created.status_code == 201, created.text
    preset = created.json()["data"]
    assert preset["media_file_id"] == file_id
    preset_id = preset["id"]

    fetched = client.get(
        f"/api/v1/content-presets/{preset_id}", headers=ORIGIN
    )
    assert fetched.status_code == 200
    assert fetched.json()["data"]["media_file_id"] == file_id

    # 省略 media_file_id = 不变。
    renamed = client.patch(
        f"/api/v1/content-presets/{preset_id}",
        json={"name": "改名"},
        headers=_headers(actor, version=1),
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["data"]["media_file_id"] == file_id

    # UUID = 设置。
    swapped = client.patch(
        f"/api/v1/content-presets/{preset_id}",
        json={"media_file_id": other_file_id},
        headers=_headers(actor, version=2),
    )
    assert swapped.status_code == 200, swapped.text
    assert swapped.json()["data"]["media_file_id"] == other_file_id

    # 清除媒体后正文可回到 4096 上限。
    cleared = client.patch(
        f"/api/v1/content-presets/{preset_id}",
        json={"media_file_id": None, "body": "长正文 {{first_name}} " + "x" * 2000},
        headers=_headers(actor, version=3),
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["data"]["media_file_id"] is None


def test_preset_media_validation_matrix(campaign_setup, client, db_engine):
    setup = campaign_setup
    actor = setup["switch"](setup["editor"])
    max_bytes = Settings(app_env="test").file_upload_max_bytes

    def create(**overrides):
        payload = {
            "name": f"媒体预设-{uuid.uuid4().hex[:8]}",
            "body": "你好 {{first_name}}",
            "locale": "zh-CN",
            "variable_keys": ["first_name"],
        }
        payload.update(overrides)
        return client.post(
            "/api/v1/content-presets",
            json=payload,
            headers=_headers(actor),
        )

    # 跨租户：404 同形，且不写任何预设行。
    other_file = _add_media_file(
        client, db_engine, setup, tenant_id=setup["other_tenant"]["id"]
    )
    before = _preset_count(db_engine, setup["tenant"]["id"])
    cross = create(media_file_id=other_file)
    assert cross.status_code == 404, cross.text
    assert cross.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert _preset_count(db_engine, setup["tenant"]["id"]) == before

    missing = create(media_file_id=str(uuid.uuid4()))
    assert missing.status_code == 404, missing.text

    not_ready_file = _add_media_file(client, db_engine, setup, status="scanning")
    not_ready = create(media_file_id=not_ready_file)
    assert not_ready.status_code == 409, not_ready.text
    assert not_ready.json()["error"]["code"] == "MEDIA_FILE_NOT_READY"

    wrong_purpose = _add_media_file(client, db_engine, setup, purpose="contact_import")
    purpose = create(media_file_id=wrong_purpose)
    assert purpose.status_code == 422, purpose.text
    assert purpose.json()["error"]["code"] == "VALIDATION_FAILED"

    bad_mime = _add_media_file(client, db_engine, setup, mime="text/plain")
    mime = create(media_file_id=bad_mime)
    assert mime.status_code == 422, mime.text
    assert mime.json()["error"]["code"] == "MEDIA_TYPE_UNSUPPORTED"

    too_large = _add_media_file(client, db_engine, setup, size_bytes=max_bytes + 1)
    size = create(media_file_id=too_large)
    assert size.status_code == 422, size.text
    assert size.json()["error"]["code"] == "MEDIA_TOO_LARGE"

    # 带媒体时正文上限 1024。
    ok_file = _add_media_file(client, db_engine, setup)
    long_body = create(media_file_id=ok_file, body="x" * 1025)
    assert long_body.status_code == 422, long_body.text
    assert long_body.json()["error"]["code"] == "VALIDATION_FAILED"
    boundary_body = "{{first_name}}" + "x" * (1024 - len("{{first_name}}"))
    assert len(boundary_body) == 1024
    assert create(media_file_id=ok_file, body=boundary_body).status_code == 201


def _preset_count(db_engine, tenant_id: str) -> int:
    with Session(db_engine) as session:
        return session.execute(
            text(
                "SELECT COUNT(*) FROM content_presets "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant_id},
        ).scalar_one()


def test_campaign_snapshot_media_and_variable_subset(campaign_setup, client, db_engine):
    setup = campaign_setup
    actor = setup["switch"](setup["editor"])
    _set_send_media(db_engine, setup, "supported")
    file_id = _add_media_file(client, db_engine, setup)
    preset = client.post(
        "/api/v1/content-presets",
        json={
            "name": "快照预设",
            "body": "你好 {{first_name}}",
            "locale": "zh-CN",
            "variable_keys": ["first_name"],
            "media_file_id": file_id,
        },
        headers=_headers(actor),
    ).json()["data"]

    body = {
        "name": "快照活动",
        "connection_id": setup["connection_id"],
        "message_template_id": setup["approved_template"],
        "locale": "zh-CN",
        "variable_bindings": {
            "first_name": {"source": "recipient.display_name", "fallback": "customer"}
        },
        "recipient_filter": {"tags": ["vip"]},
        "content_preset_id": preset["id"],
        "content_preset_version": preset["version"],
    }
    created = client.post(
        "/api/v1/campaigns",
        json=body,
        headers=_headers(actor, key=f"media-snapshot-{uuid.uuid4().hex[:10]}"),
    )
    assert created.status_code == 201, created.text
    snapshot = created.json()["data"]["content_preset_snapshot"]
    assert "media_file_id" in snapshot
    assert snapshot["media_file_id"] == file_id

    # 旧快照（无该键）读取补 null，快照本体不变。
    tenant_id = setup["tenant"]["id"]
    with Session(db_engine) as session:
        row = session.get(Campaign, (tenant_id, created.json()["data"]["id"]))
        content = dict(row.content)
        legacy = {k: v for k, v in content["content_preset"].items() if k != "media_file_id"}
        row.content = {**content, "content_preset": legacy}
        session.commit()
    legacy_view = client.get(
        f"/api/v1/campaigns/{created.json()['data']['id']}", headers=ORIGIN
    )
    assert legacy_view.status_code == 200, legacy_view.text
    assert legacy_view.json()["data"]["content_preset_snapshot"]["media_file_id"] is None

    # 预设变量不是模板声明变量的子集 -> 422（媒体预设才收紧）。
    superset_preset = client.post(
        "/api/v1/content-presets",
        json={
            "name": "超集预设",
            "body": "{{first_name}} {{extra_key}}",
            "locale": "zh-CN",
            "variable_keys": ["first_name", "extra_key"],
            "media_file_id": file_id,
        },
        headers=_headers(actor),
    )
    assert superset_preset.status_code == 201, superset_preset.text
    superset = superset_preset.json()["data"]
    rejected = client.post(
        "/api/v1/campaigns",
        json={
            **body,
            "content_preset_id": superset["id"],
            "content_preset_version": superset["version"],
        },
        headers=_headers(actor, key=f"media-superset-{uuid.uuid4().hex[:10]}"),
    )
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["error"]["code"] == "VALIDATION_FAILED"


def _seed_draft_with_validation(db_engine, setup, media_file_id: str) -> dict:
    """draft 活动 + 一条 succeeded validation（token 用明文对照哈希）。"""

    tenant_id = setup["tenant"]["id"]
    member_id = setup["editor"]["id"]
    campaign_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    token = f"token-{uuid.uuid4().hex}"
    now = _now()
    template_id, template_body = _seed_sendable_template(db_engine, setup)
    config_hash = hashlib.sha256(b"draft-media").hexdigest()
    preset_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        session.add(
            ContentPreset(
                tenant_id=tenant_id,
                id=preset_id,
                name=f"排期媒体预设-{uuid.uuid4().hex[:8]}",
                body="你好 {{first_name}}",
                locale="zh-CN",
                variable_keys=["first_name"],
                media_file_id=media_file_id,
                enabled=True,
                created_by=member_id,
            )
        )
        session.flush()
        session.add(
            Campaign(
                tenant_id=tenant_id,
                id=campaign_id,
                connection_id=setup["connection_id"],
                message_template_id=template_id,
                created_by=member_id,
                name="排期媒体活动",
                locale="zh-CN",
                content={
                    "message_template": template_body,
                    "content_preset": {
                        "id": preset_id,
                        "version": 1,
                        "name": "媒体预设",
                        "body": "你好 {{first_name}}",
                        "locale": "zh-CN",
                        "variable_keys": ["first_name"],
                        "media_file_id": media_file_id,
                    },
                },
                audience={},
                variable_bindings={
                    "first_name": {
                        "source": "recipient.display_name",
                        "fallback": "customer",
                    }
                },
                content_preset_id=preset_id,
                content_preset_version=1,
                config_hash=config_hash,
                status="draft",
                version=1,
            )
        )
        session.add(
            JobRun(
                tenant_id=tenant_id,
                id=job_id,
                kind="campaign_validate",
                resource_type="campaign",
                resource_id=campaign_id,
                initiator_type="member",
                initiator_id=member_id,
                expected_resource_version=1,
                status="succeeded",
                processed=1,
                succeeded=1,
                failed=0,
                attempt=1,
            )
        )
        session.flush()
        session.add(
            CampaignValidation(
                tenant_id=tenant_id,
                campaign_id=campaign_id,
                job_id=job_id,
                campaign_version=1,
                config_hash=config_hash,
                validation_token_hash=hashlib.sha256(token.encode()).hexdigest(),
                expires_at=now + timedelta(minutes=10),
                eligible_count=2,
                suppressed_count=0,
                errors=[],
            )
        )
        session.commit()
    return {"campaign_id": campaign_id, "token": token}


def test_schedule_blocks_media_without_capability_zero_write(
    campaign_setup, client, db_engine
):
    setup = campaign_setup
    actor = setup["switch"](setup["editor"])
    file_id = _add_media_file(client, db_engine, setup)
    seeded = _seed_draft_with_validation(db_engine, setup, file_id)
    _set_send_media(db_engine, setup, "unverified")
    tenant_id = setup["tenant"]["id"]

    response = client.post(
        f"/api/v1/campaigns/{seeded['campaign_id']}/schedule",
        json={
            "validation_token": seeded["token"],
            "scheduled_at": (_now() + timedelta(minutes=5)).isoformat() + "Z",
        },
        headers=_headers(actor, version=1),
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "PROVIDER_CAPABILITY_UNSUPPORTED"

    with Session(db_engine) as session:
        campaign = session.get(Campaign, (tenant_id, seeded["campaign_id"]))
        assert campaign.status == "draft"
        assert campaign.scheduled_at is None
        assert campaign.version == 1
        dispatch_jobs = session.execute(
            select(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.kind == "campaign_dispatch",
                JobRun.resource_id == seeded["campaign_id"],
            )
        ).scalars().all()
        assert dispatch_jobs == []
        recipients = session.execute(
            select(CampaignRecipient).where(
                CampaignRecipient.tenant_id == tenant_id,
                CampaignRecipient.campaign_id == seeded["campaign_id"],
            )
        ).scalars().all()
        assert recipients == []


def test_dispatch_materializes_media_with_rendered_captions(
    campaign_setup, client, db_engine
):
    setup = campaign_setup
    actor = setup["switch"](setup["editor"])
    file_id = _add_media_file(client, db_engine, setup)
    seeded = _seed_media_campaign(
        db_engine, setup, file_id, recipients=("Alice", "Bob", "Cara")
    )
    tenant_id = setup["tenant"]["id"]

    assert dispatch.process_next_dispatch(Settings(app_env="test")) is True
    campaign, job, messages = _campaign_rows(
        db_engine, tenant_id, seeded["campaign_id"]
    )
    assert len(messages) == 3, messages
    by_caption = {}
    for message in messages:
        assert message.kind == "media"
        assert message.file_id == file_id
        assert message.purpose == "marketing"
        assert message.message_template_id is None
        assert message.template_version is None
        assert message.locale is None
        assert message.variables_json is None
        assert message.caption in {"你好 Alice", "你好 Bob", "你好 Cara"}
        by_caption[message.caption] = message
    assert set(by_caption) == {"你好 Alice", "你好 Bob", "你好 Cara"}
    assert len({message.client_message_id for message in messages}) == 3
    # client_message_id 是 tenant+campaign+contact+step 确定性值：逐收件人比对。
    with Session(db_engine) as session:
        pairs = session.execute(
            select(CampaignRecipient.contact_id, Message.client_message_id)
            .join(
                Message,
                (Message.tenant_id == CampaignRecipient.tenant_id)
                & (Message.id == CampaignRecipient.message_id),
            )
            .where(
                CampaignRecipient.tenant_id == tenant_id,
                CampaignRecipient.campaign_id == seeded["campaign_id"],
            )
        ).all()
    assert len(pairs) == 3
    for contact_id, client_message_id in pairs:
        assert client_message_id == dispatch.client_message_id_for(
            tenant_id, seeded["campaign_id"], contact_id, 1
        )

    # 重领同键复用：不新增第二条消息。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET next_retry_at=UTC_TIMESTAMP(6), lease_until=NULL, "
                "status='pending' WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND resource_id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": seeded["campaign_id"]},
        )
    dispatch.process_next_dispatch(Settings(app_env="test"))
    _, _, again = _campaign_rows(db_engine, tenant_id, seeded["campaign_id"])
    assert len(again) == 3


def test_dispatch_media_capability_dropped_pauses_batch(
    campaign_setup, client, db_engine
):
    setup = campaign_setup
    actor = setup["switch"](setup["editor"])
    file_id = _add_media_file(client, db_engine, setup)
    seeded = _seed_media_campaign(db_engine, setup, file_id, send_media="unverified")
    tenant_id = setup["tenant"]["id"]

    dispatch.process_next_dispatch(Settings(app_env="test"))
    campaign, job, messages = _campaign_rows(
        db_engine, tenant_id, seeded["campaign_id"]
    )
    assert messages == []
    assert campaign.status == "paused"
    assert job.status == "retrying"
    assert job.error_code == "CAMPAIGN_MEDIA_UNSUPPORTED"


def test_dispatch_media_file_missing_pauses_batch(campaign_setup, client, db_engine):
    setup = campaign_setup
    actor = setup["switch"](setup["editor"])
    file_id = _add_media_file(client, db_engine, setup)
    seeded = _seed_media_campaign(db_engine, setup, file_id)

    with Session(db_engine) as session:
        session.execute(
            text(
                "DELETE FROM files WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": setup["tenant"]["id"], "id": file_id},
        )
        session.commit()

    dispatch.process_next_dispatch(Settings(app_env="test"))
    campaign, job, messages = _campaign_rows(
        db_engine, setup["tenant"]["id"], seeded["campaign_id"]
    )
    assert messages == []
    assert campaign.status == "paused"
    assert job.status == "retrying"
    assert job.error_code == "CAMPAIGN_MEDIA_UNAVAILABLE"


def _materialize_media(campaign_setup, client, db_engine, *, recipients=("Alice",)):
    setup = campaign_setup
    actor = setup["switch"](setup["editor"])
    file_id = _add_media_file(client, db_engine, setup)
    seeded = _seed_media_campaign(db_engine, setup, file_id, recipients=recipients)
    assert dispatch.process_next_dispatch(Settings(app_env="test")) is True
    with Session(db_engine) as session:
        campaign = session.get(
            Campaign, (setup["tenant"]["id"], seeded["campaign_id"])
        )
        campaign.status = "running"
        session.commit()
    return setup, file_id, seeded


def _run_worker(client, db_engine, setup, adapter):
    settings = client.app.state.settings
    return outbound.process_next_outbound(settings=settings, adapter=adapter)


def test_worker_media_capability_failure_not_downgraded(
    campaign_setup, client, db_engine
):
    setup, file_id, seeded = _materialize_media(campaign_setup, client, db_engine)
    tenant_id = setup["tenant"]["id"]
    _set_send_media(db_engine, setup, "unverified")
    adapter = RecordingAdapter()

    assert _run_worker(client, db_engine, setup, adapter) is True
    assert adapter.media_calls == []
    assert adapter.text_calls == []
    assert adapter.template_calls == []
    _, _, messages = _campaign_rows(db_engine, tenant_id, seeded["campaign_id"])
    assert len(messages) == 1
    message = messages[0]
    assert message.kind == "media"
    assert message.file_id == file_id
    assert message.status == "failed"
    assert message.error_code == "provider_capability_unsupported"


def test_worker_media_file_deleted_fails_without_send(
    campaign_setup, client, db_engine
):
    setup, file_id, seeded = _materialize_media(campaign_setup, client, db_engine)
    tenant_id = setup["tenant"]["id"]
    with Session(db_engine) as session:
        session.execute(
            text(
                "DELETE FROM files WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": file_id},
        )
        session.commit()
    adapter = RecordingAdapter()

    assert _run_worker(client, db_engine, setup, adapter) is True
    assert adapter.media_calls == []
    assert adapter.text_calls == []
    assert adapter.template_calls == []
    _, _, messages = _campaign_rows(db_engine, tenant_id, seeded["campaign_id"])
    message = messages[0]
    assert message.kind == "media"
    assert message.status == "failed"
    assert message.error_code == "media_file_unavailable"


def test_worker_media_send_uses_rendered_caption(
    campaign_setup, client, db_engine
):
    setup, file_id, seeded = _materialize_media(
        campaign_setup, client, db_engine, recipients=("Alice",)
    )
    adapter = RecordingAdapter()

    assert _run_worker(client, db_engine, setup, adapter) is True
    assert len(adapter.media_calls) == 1
    external_id, recipient, media = adapter.media_calls[0]
    assert media.caption == "你好 Alice"
    assert media.mime == "image/png"
    assert media.content
    assert adapter.text_calls == []
    assert adapter.template_calls == []
    _, _, messages = _campaign_rows(
        db_engine, setup["tenant"]["id"], seeded["campaign_id"]
    )
    assert messages[0].status == "accepted"
    assert messages[0].kind == "media"
