"""T06-A2F keyword integration fixtures."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import (
    Contact,
    Conversation,
    Message,
    QuotaBucket,
)
from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
KEYWORD_PERMISSIONS = (
    "keyword_rules.read",
    "keyword_rules.write",
    "keyword_hits.read",
    "keyword_scan.run",
    "messages.read",
    "messages.send",
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_role(
    db_engine,
    tenant_id: str,
    *,
    member_id: str,
    codes: tuple[str, ...],
) -> None:
    now = _now()
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles "
                "(tenant_id,id,created_at,updated_at,version,name,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:role,'-','')),:now,:now,1,:name,1)"
            ),
            {
                "tenant": tenant_id,
                "role": role_id,
                "now": now,
                "name": f"keyword-{uuid.uuid4().hex[:8]}",
            },
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions "
                    "(tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    "UNHEX(REPLACE(:role,'-','')),:code)"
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
                "INSERT INTO member_roles "
                "(tenant_id,id,created_at,updated_at,version,membership_id,role_id) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:role,'-','')))"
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
def keyword_setup(
    client,
    db_engine,
    make_tenant,
    make_organization,
    make_user,
    make_membership,
):
    tenant = make_tenant()
    other_tenant = make_tenant()
    org = make_organization(tenant_id=tenant["id"], name="关键词组织")

    def make_actor(
        actor_tenant: dict,
        *,
        login_name: str,
        organization_id: str | None,
        codes: tuple[str, ...],
    ) -> dict:
        user = make_user(password_hash=sec.hash_password("keyword-password-123"))
        member = make_membership(
            tenant_id=actor_tenant["id"],
            user_id=user["id"],
            organization_id=organization_id,
            login_name=login_name,
            display_name=login_name,
            status="active",
        )
        if codes:
            _seed_role(
                db_engine,
                actor_tenant["id"],
                member_id=member["id"],
                codes=codes,
            )
        return {
            "tenant": actor_tenant,
            "member_id": member["id"],
            "login_name": login_name,
            "codes": codes,
        }

    actors = {
        "writer": make_actor(
            tenant,
            login_name="keyword-writer",
            organization_id=org["id"],
            codes=KEYWORD_PERMISSIONS,
        ),
        "reader": make_actor(
            tenant,
            login_name="keyword-reader",
            organization_id=org["id"],
            codes=("keyword_rules.read", "keyword_hits.read", "messages.read"),
        ),
        "hits_only": make_actor(
            tenant,
            login_name="keyword-hits-only",
            organization_id=org["id"],
            codes=("keyword_hits.read",),
        ),
        "scan_operator": make_actor(
            tenant,
            login_name="keyword-scan-operator",
            organization_id=org["id"],
            codes=("keyword_hits.read", "keyword_scan.run"),
        ),
        "no_permission": make_actor(
            tenant,
            login_name="keyword-denied",
            organization_id=org["id"],
            codes=(),
        ),
        "other_tenant": make_actor(
            other_tenant,
            login_name="keyword-other",
            organization_id=None,
            codes=KEYWORD_PERMISSIONS,
        ),
    }

    now = _now()
    with Session(db_engine) as session:
        provider = ProviderConfig(
            tenant_id=tenant["id"],
            provider="evolution",
            name="Keyword provider",
            secret_ref=None,
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        session.add(provider)
        session.flush()
        connection = BusinessConnection(
            tenant_id=tenant["id"],
            provider_config_id=provider.id,
            provider="evolution",
            external_business_id=f"keyword-{uuid.uuid4().hex[:10]}",
            name="Keyword connection",
            status="active",
            authorized_at=now,
            last_checked_at=now,
        )
        contact = Contact(
            tenant_id=tenant["id"],
            phone_e164=f"+86139{uuid.uuid4().int % 10**8:08d}",
            display_name="Keyword Contact",
            source="provider",
            suppressed=False,
        )
        session.add_all((connection, contact))
        session.flush()
        conversation = Conversation(
            tenant_id=tenant["id"],
            connection_id=connection.id,
            contact_id=contact.id,
            external_chat_id=f"keyword-{uuid.uuid4().hex[:8]}@s.whatsapp.net",
            last_message_at=now,
            last_inbound_at=now,
            last_message_seq=2,
            archived=False,
            starred=False,
        )
        session.add(conversation)
        session.flush()
        messages = [
            Message(
                tenant_id=tenant["id"],
                conversation_id=conversation.id,
                connection_id=connection.id,
                seq=1,
                direction="inbound",
                kind="text",
                body="请报价",
                external_message_id=f"keyword-message-{uuid.uuid4().hex}",
                occurred_at=now,
            ),
            Message(
                tenant_id=tenant["id"],
                conversation_id=conversation.id,
                connection_id=connection.id,
                seq=2,
                direction="inbound",
                kind="text",
                body="报价已发送",
                external_message_id=f"keyword-message-{uuid.uuid4().hex}",
                occurred_at=now,
            ),
        ]
        session.add_all(messages)
        session.add(
            QuotaBucket(
                tenant_id=tenant["id"],
                metric="messages",
                period_start=now.replace(
                    day=1,
                    hour=0,
                    minute=0,
                    second=0,
                    microsecond=0,
                ),
                limit=100,
                reserved=0,
                consumed=0,
            )
        )
        session.flush()
        connection_id = connection.id
        conversation_id = conversation.id
        message_rows = [
            {
                "id": message.id,
                "body": message.body,
                "direction": message.direction,
            }
            for message in messages
        ]
        session.commit()

    def switch(actor: dict) -> dict:
        client.cookies.clear()
        response = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": actor["tenant"]["code"],
                "username": actor["login_name"],
                "password": "keyword-password-123",
            },
            headers=ORIGIN,
        )
        assert response.status_code == 200, response.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return {**actor, "csrf": csrf}

    return {
        "tenant": tenant,
        "other_tenant": other_tenant,
        "org": org,
        "actors": actors,
        "switch": switch,
        "connection_id": connection_id,
        "conversation_id": conversation_id,
        "messages": message_rows,
    }
