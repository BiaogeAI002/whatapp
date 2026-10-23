"""T04-A 会话 API 集成夹具：M 会话、连接/联系人资源与合成成员。"""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderEvent
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import Contact, Conversation, Message
from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
CONVERSATION_PERMISSIONS = (
    "messages.read",
    "conversations.create",
    "conversations.update",
    "conversations.assign",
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
            for seq, direction, body in rows:
                message = Message(
                    tenant_id=tenant_id,
                    conversation_id=conversation_id,
                    connection_id=connection_id,
                    seq=seq,
                    direction=direction,
                    kind="text",
                    body=body,
                    external_message_id=f"wamid.{uuid.uuid4().hex}",
                    occurred_at=now,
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
