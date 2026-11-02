"""F07.01-A web-support API fixtures."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.identity import security as sec
from app.modules.web_support.models import VisitorConversation, VisitorMessage

ORIGIN = {"Origin": "http://testserver"}
PERMISSIONS = (
    "visitor_conversations.read",
    "visitor_conversations.write",
    "visitor_conversations.assign",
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
                "name": f"web-support-{uuid.uuid4().hex[:8]}",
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
def web_support_setup(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    tenant = make_tenant()
    other_tenant = make_tenant()

    def make_actor(
        actor_tenant: dict,
        login_name: str,
        codes: tuple[str, ...],
    ) -> dict:
        user = make_user(password_hash=sec.hash_password("web-support-password-123"))
        member = make_membership(
            tenant_id=actor_tenant["id"],
            user_id=user["id"],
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
        }

    actors = {
        "member_a": make_actor(tenant, "support-a", PERMISSIONS),
        "member_b": make_actor(tenant, "support-b", PERMISSIONS),
        "reader": make_actor(
            tenant,
            "support-reader",
            ("visitor_conversations.read",),
        ),
        "other": make_actor(other_tenant, "support-other", PERMISSIONS),
    }
    now = _now()
    with Session(db_engine) as session:
        conversations = [
            VisitorConversation(
                tenant_id=tenant["id"],
                visitor_session_id=str(uuid.uuid4()),
                publication_id=None,
                status="open",
                last_message_seq=1,
                last_message_at=now,
                created_at=now,
                updated_at=now,
                version=1,
            ),
            VisitorConversation(
                tenant_id=tenant["id"],
                visitor_session_id=str(uuid.uuid4()),
                publication_id=None,
                status="open",
                last_message_seq=1,
                last_message_at=now,
                created_at=now,
                updated_at=now,
                version=1,
            ),
            VisitorConversation(
                tenant_id=other_tenant["id"],
                visitor_session_id=str(uuid.uuid4()),
                publication_id=None,
                status="open",
                last_message_seq=1,
                last_message_at=now,
                created_at=now,
                updated_at=now,
                version=1,
            ),
        ]
        session.add_all(conversations)
        session.flush()
        messages = [
            VisitorMessage(
                tenant_id=conversation.tenant_id,
                conversation_id=conversation.id,
                sender_type="visitor",
                sender_id=conversation.visitor_session_id,
                client_message_id=str(uuid.uuid4()),
                seq=1,
                body=f"访客咨询 {index + 1}",
                occurred_at=now,
                created_at=now,
                updated_at=now,
                version=1,
            )
            for index, conversation in enumerate(conversations)
        ]
        session.add_all(messages)
        session.commit()
        conversation_ids = [conversation.id for conversation in conversations]
        message_ids = [message.id for message in messages]

    def switch(actor: dict) -> dict:
        client.cookies.clear()
        response = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": actor["tenant"]["code"],
                "username": actor["login_name"],
                "password": "web-support-password-123",
            },
            headers=ORIGIN,
        )
        assert response.status_code == 200, response.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return {**actor, "csrf": csrf}

    return {
        "tenant": tenant,
        "other_tenant": other_tenant,
        "actors": actors,
        "conversations": conversation_ids[:2],
        "other_conversation": conversation_ids[2],
        "messages": message_ids[:2],
        "switch": switch,
    }
