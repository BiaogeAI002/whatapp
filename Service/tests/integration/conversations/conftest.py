"""T04-A 会话 API 集成夹具：M 会话、连接/联系人资源与合成成员。"""

import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderEvent
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import (
    Contact,
    Conversation,
    Message,
    MessageAttachment,
    QuotaBucket,
)
from app.modules.files.models import FileRecord
from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
CONVERSATION_PERMISSIONS = (
    "messages.read",
    "conversations.create",
    "conversations.update",
    "conversations.assign",
    "messages.send",
)


def headers(csrf: str, key: str | None = None, **extra: str) -> dict[str, str]:
    result = {**ORIGIN, "X-CSRF-Token": csrf, **extra}
    if key is not None:
        result["Idempotency-Key"] = key
    return result


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_role(db_engine, tenant_id: str, *, member_id: str, codes: tuple[str, ...]) -> None:
    now = _now()
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:role,'-','')),"
                ":now,:now,1,:name,1)"
            ),
            {
                "tenant": tenant_id,
                "role": role_id,
                "now": now,
                "name": f"conversation-{uuid.uuid4().hex[:8]}",
            },
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions"
                    " (tenant_id,id,created_at,updated_at,version,role_id,permission_code)"
                    " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                    ":now,:now,1,UNHEX(REPLACE(:role,'-','')),:code)"
                ),
                {
                    "tenant": tenant_id,
                    "id": str(uuid.uuid4()),
                    "now": now,
                    "role": role_id,
                    "code": code,
                },
            )
        connection.execute(
            text(
                "INSERT INTO member_roles"
                " (tenant_id,id,created_at,updated_at,version,membership_id,role_id)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                ":now,:now,1,UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:role,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": str(uuid.uuid4()),
                "now": now,
                "member": member_id,
                "role": role_id,
            },
        )


@pytest.fixture()
def login_in_tenant(client, db_engine, make_user, make_membership):
    """在同一租户创建 active 成员、授予明确权限并登录。"""

    def _login(
        tenant: dict,
        *,
        codes: tuple[str, ...] = CONVERSATION_PERMISSIONS,
        login_name: str | None = None,
    ) -> dict:
        if set(codes) & sec.ADMIN_PERMISSIONS:
            raise AssertionError("conversation tests use non-admin permission sets")
        username = login_name or f"conv-{uuid.uuid4().hex[:8]}"
        user = make_user(password_hash=sec.hash_password("correct-password-123"))
        member = make_membership(
            tenant_id=tenant["id"],
            user_id=user["id"],
            login_name=username,
            display_name=username,
            status="active",
        )
        if codes:
            _seed_role(
                db_engine,
                tenant["id"],
                member_id=member["id"],
                codes=codes,
            )
        login = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": tenant["code"],
                "username": username,
                "password": "correct-password-123",
            },
            headers=ORIGIN,
        )
        assert login.status_code == 200, login.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return {"member_id": member["id"], "csrf": csrf}

    return _login


@pytest.fixture()
def seed_operator(login_in_tenant, make_tenant):
    def _seed(*, codes: tuple[str, ...] = CONVERSATION_PERMISSIONS) -> dict:
        tenant = make_tenant()
        actor = login_in_tenant(tenant, codes=codes)
        return {"tenant": tenant, **actor}

    return _seed


@pytest.fixture()
def make_conversation_assets(db_engine):
    """为指定租户写入一条 enabled provider、active connection 和本地联系人。"""

    def _make(tenant_id: str) -> dict:
        with Session(db_engine) as session:
            provider = ProviderConfig(
                tenant_id=tenant_id,
                provider="evolution",
                name=f"Provider {uuid.uuid4().hex[:8]}",
                secret_ref=None,
                capabilities={"messaging": "unverified"},
                enabled=True,
            )
            session.add(provider)
            session.flush()
            connection = BusinessConnection(
                tenant_id=tenant_id,
                provider_config_id=provider.id,
                provider="evolution",
                external_business_id=f"instance-{uuid.uuid4().hex[:12]}",
                name="Conversation connection",
                status="active",
                authorized_at=_now(),
                last_checked_at=_now(),
            )
            contact = Contact(
                tenant_id=tenant_id,
                phone_e164=f"+86138{uuid.uuid4().int % 10**8:08d}",
                display_name="合成联系人",
                source="provider",
                suppressed=False,
            )
            session.add_all((connection, contact))
            session.commit()
            return {
                "connection_id": connection.id,
                "contact_id": contact.id,
                "instance": connection.external_business_id,
            }

    return _make


@pytest.fixture()
def conversation_setup(
    seed_operator,
    make_conversation_assets,
    make_tenant,
    make_membership,
):
    actor = seed_operator()
    tenant_id = actor["tenant"]["id"]
    assets = make_conversation_assets(tenant_id)
    secondary_assets = make_conversation_assets(tenant_id)
    assignee = make_membership(
        tenant_id=tenant_id,
        display_name="会话负责人",
        status="active",
    )
    other_tenant = make_tenant()
    other_assets = make_conversation_assets(other_tenant["id"])
    other_member = make_membership(
        tenant_id=other_tenant["id"],
        display_name="其他租户成员",
        status="active",
    )
    return {
        **actor,
        **assets,
        "secondary_connection_id": secondary_assets["connection_id"],
        "secondary_contact_id": secondary_assets["contact_id"],
        "secondary_instance": secondary_assets["instance"],
        "assignee_id": assignee["id"],
        "other_tenant": other_tenant,
        "other_connection_id": other_assets["connection_id"],
        "other_contact_id": other_assets["contact_id"],
        "other_member_id": other_member["id"],
    }


@pytest.fixture()
def add_messages(db_engine):
    """按给定 seq 写消息并同步会话最近消息水位，供读取/未读测试使用。"""

    def _add(
        *,
        tenant_id: str,
        conversation_id: str,
        connection_id: str,
        rows: list[tuple[int, str, str]],
    ) -> list[dict]:
        now = _now()
        with Session(db_engine) as session:
            messages = []
            first_inbound_id = str(uuid.uuid4())
            next_inbound = True
            for seq, direction, body in rows:
                message_id = str(uuid.uuid4())
                outbound = direction == "outbound"
                if not outbound and next_inbound:
                    message_id = first_inbound_id
                    next_inbound = False
                message = Message(
                    tenant_id=tenant_id,
                    id=message_id,
                    conversation_id=conversation_id,
                    connection_id=connection_id,
                    seq=seq,
                    direction=direction,
                    kind="text",
                    body=body,
                    external_message_id=f"wamid.{uuid.uuid4().hex}",
                    occurred_at=now,
                    status="queued" if outbound else None,
                    client_message_id=str(uuid.uuid4()) if outbound else None,
                    purpose="service" if outbound else None,
                    initiator_type="member" if outbound else None,
                    initiator_id=str(uuid.uuid4()) if outbound else None,
                    business_basis_type="inbound_reply" if outbound else None,
                    business_basis_id=first_inbound_id if outbound else None,
                    policy_version="test-f06.02a" if outbound else None,
                    recipient_snapshot_ciphertext=(
                        "test-ciphertext" if outbound else None
                    ),
                    intent_hash=(
                        uuid.uuid4().hex + uuid.uuid4().hex[:32]
                        if outbound
                        else None
                    ),
                )
                session.add(message)
                messages.append(message)
            conversation = session.get(Conversation, (tenant_id, conversation_id))
            assert conversation is not None
            conversation.last_message_seq = max(seq for seq, _, _ in rows)
            conversation.last_message_at = now
            if any(direction == "inbound" for _, direction, _ in rows):
                conversation.last_inbound_at = now
            session.commit()
            return [
                {"id": message.id, "seq": message.seq, "direction": message.direction}
                for message in messages
            ]

    return _add


@pytest.fixture()
def add_quota_bucket(db_engine):
    """为发送测试建立显式最小额度桶，不提供产品默认额度。"""

    def _add(
        *,
        tenant_id: str,
        metric: str = "messages",
        limit: int = 20,
        reserved: int = 0,
        consumed: int = 0,
    ) -> dict:
        now = _now()
        period_start = now.replace(
            day=1,
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )
        with Session(db_engine) as session:
            bucket = QuotaBucket(
                tenant_id=tenant_id,
                metric=metric,
                period_start=period_start,
                limit=limit,
                reserved=reserved,
                consumed=consumed,
            )
            session.add(bucket)
            session.commit()
            return {
                "id": bucket.id,
                "metric": bucket.metric,
                "period_start": bucket.period_start,
                "limit": bucket.limit,
            }

    return _add


@pytest.fixture()
def outbound_ready(
    client,
    conversation_setup,
    add_messages,
    add_quota_bucket,
    db_engine,
):
    """准备带外部收件人、可信回复依据和显式额度桶的发送闭环。"""

    setup = conversation_setup
    conversation = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers=headers(setup["csrf"], "outbound-conversation-create"),
    ).json()["data"]
    with Session(db_engine) as session:
        row = session.get(
            Conversation,
            (setup["tenant"]["id"], conversation["id"]),
        )
        assert row is not None
        row.external_chat_id = "8613800000000@s.whatsapp.net"
        session.commit()
    basis = add_messages(
        tenant_id=setup["tenant"]["id"],
        conversation_id=conversation["id"],
        connection_id=setup["connection_id"],
        rows=[(1, "inbound", "客户询问服务")],
    )[0]
    bucket = add_quota_bucket(tenant_id=setup["tenant"]["id"])
    return {
        **setup,
        "conversation": conversation,
        "basis_id": basis["id"],
        "quota_bucket": bucket,
    }


@pytest.fixture()
def configure_inbound_adapter(client):
    """把 webhook token 与 provider event 验证接到确定性测试适配器。"""

    settings = client.app.state.settings
    object.__setattr__(settings, "evolution_webhook_token", "webhook-secret")

    class _InboundAdapter:
        def verify_webhook(
            self,
            *,
            headers: dict[str, str],
            payload: dict,
            expected_token: str,
        ) -> ProviderEvent:
            assert headers.get("x-wa-webhook-token") == expected_token
            event_at = datetime.fromisoformat(str(payload["date_time"]).replace("Z", "+00:00"))
            return ProviderEvent(
                event=str(payload["event"]),
                instance=str(payload["instance"]),
                provider_event_at=event_at.replace(tzinfo=None),
                payload=payload,
            )

        def close(self) -> None:
            return None

    client.app.state.provider_adapter_factory = lambda settings: _InboundAdapter()


@pytest.fixture()
def inbound_media_setup(
    client,
    conversation_setup,
    configure_inbound_adapter,
    db_engine,
):
    """Create one pending image attachment through the real webhook path."""

    payload = {
        "event": "messages.upsert",
        "instance": conversation_setup["instance"],
        "date_time": "2026-11-20T10:00:00.000Z",
        "data": {
            "key": {
                "remoteJid": "8613800000000@s.whatsapp.net",
                "fromMe": False,
                "id": f"wamid.{uuid.uuid4().hex}",
            },
            "pushName": "Media Sender",
            "message": {
                "imageMessage": {
                    "caption": "待接收图片",
                    "mimetype": "image/jpeg",
                }
            },
            "messageTimestamp": 1_763_632_800,
        },
    }
    response = client.post(
        f"/api/v1/webhooks/provider/{conversation_setup['connection_id']}",
        json=payload,
        headers={
            "Origin": "http://testserver",
            "X-WA-Webhook-Token": "webhook-secret",
        },
    )
    assert response.status_code == 200, response.text
    with Session(db_engine) as session:
        message = session.execute(
            select(Message).where(
                Message.tenant_id == conversation_setup["tenant"]["id"]
            )
        ).scalar_one()
    return {
        **conversation_setup,
        "conversation_id": message.conversation_id,
        "message_id": message.id,
    }


@pytest.fixture()
def inbound_media_ready(
    client,
    conversation_setup,
    login_in_tenant,
    db_engine,
    tmp_path,
):
    setup = conversation_setup
    tenant_id = setup["tenant"]["id"]
    content = b"\x89PNG\r\n\x1a\nimage"
    timestamp = _now()
    file_id = str(uuid.uuid4())
    storage_key = f"tenants/{tenant_id}/message-media/{file_id}"
    object.__setattr__(
        client.app.state.settings,
        "files_private_dir",
        str(tmp_path / "private-files"),
    )
    path = Path(client.app.state.settings.files_private_dir) / storage_key
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(content)

    with Session(db_engine) as session:
        conversation = Conversation(
            tenant_id=tenant_id,
            connection_id=setup["connection_id"],
            contact_id=setup["contact_id"],
            external_chat_id="8613800000000@s.whatsapp.net",
            last_message_at=timestamp,
            last_inbound_at=timestamp,
            last_message_seq=1,
            archived=False,
            starred=False,
        )
        session.add(conversation)
        session.flush()
        message = Message(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            connection_id=setup["connection_id"],
            seq=1,
            direction="inbound",
            kind="media",
            body=None,
            caption="现场照片",
            file_id=file_id,
            external_message_id=f"wamid.{uuid.uuid4().hex}",
            occurred_at=timestamp,
        )
        session.add(message)
        session.add(
            FileRecord(
                tenant_id=tenant_id,
                id=file_id,
                purpose="message_attachment",
                storage_key=storage_key,
                filename="photo.png",
                declared_mime="image/png",
                detected_mime="image/png",
                size_bytes=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                status="ready",
                upload_token_hash=None,
                upload_expires_at=None,
                uploaded_at=timestamp,
                expires_at=None,
                scan_engine="test",
                scan_checked_at=timestamp,
                error_code=None,
                created_by=None,
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        session.flush()
        attachment = MessageAttachment(
            tenant_id=tenant_id,
            message_id=message.id,
            media_type="image",
            status="ready",
            file_id=file_id,
            fetch_attempt=1,
            scan_attempt=1,
            next_retry_at=None,
            lease_until=None,
            lease_generation=2,
            error_code=None,
        )
        session.add(attachment)
        session.commit()
        result = {
            "tenant": setup["tenant"],
            "connection_id": setup["connection_id"],
            "conversation_id": conversation.id,
            "message_id": message.id,
            "attachment_id": attachment.id,
            "file_id": file_id,
            "content": content,
            "csrf": setup["csrf"],
        }

    def switch_second_member() -> dict:
        return login_in_tenant(
            setup["tenant"],
            codes=("messages.read",),
            login_name=f"media-second-{uuid.uuid4().hex[:8]}",
        )

    def switch_file_admin() -> dict:
        return login_in_tenant(
            setup["tenant"],
            codes=("files.read", "files.write"),
            login_name=f"media-files-{uuid.uuid4().hex[:8]}",
        )

    def switch_other_tenant() -> dict:
        return login_in_tenant(
            setup["other_tenant"],
            codes=("messages.read",),
            login_name=f"media-other-{uuid.uuid4().hex[:8]}",
        )

    return {
        **result,
        "switch_second_member": switch_second_member,
        "switch_file_admin": switch_file_admin,
        "switch_other_tenant": switch_other_tenant,
    }
