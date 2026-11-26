"""F06.02C T2：模板 worker claim/dispatch、三态终态与 reply-bases。"""

import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.integrations.providers.base import (
    ProviderError,
    ProviderSendResult,
    ProviderTemplateSend,
)
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations import outbound
from app.modules.conversations.models import (
    Conversation,
    Message,
    QuotaReservation,
)
from app.modules.identity.models import Membership
from app.modules.message_templates.models import MessageTemplate

ORIGIN = {"Origin": "http://testserver"}


class _FakeTemplateAdapter:
    def __init__(self, *, result=None, error=None):
        self.calls: list[tuple[str, str, ProviderTemplateSend]] = []
        self._result = result or ProviderSendResult(external_message_id="wamid.tpl.1")
        self._error = error

    def send_template(self, external_id, recipient, template):
        self.calls.append((external_id, recipient, template))
        if self._error is not None:
            raise self._error
        return self._result


def _create_conversation(client, setup, db_engine) -> dict:
    created = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": setup["connection_id"],
            "contact_id": setup["contact_id"],
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": setup["csrf"],
            "Idempotency-Key": "template-worker-conversation",
        },
    )
    assert created.status_code in (200, 201), created.text
    conversation = created.json()["data"]
    with Session(db_engine) as session:
        row = session.get(Conversation, (setup["tenant"]["id"], conversation["id"]))
        assert row is not None
        row.external_chat_id = "8613800000000@s.whatsapp.net"
        session.commit()
    return conversation


def _set_capability(db_engine, setup, value: str) -> None:
    with Session(db_engine) as session:
        connection = session.get(
            BusinessConnection, (setup["tenant"]["id"], setup["connection_id"])
        )
        provider = session.get(
            ProviderConfig,
            (setup["tenant"]["id"], connection.provider_config_id),
        )
        provider.capabilities = {**provider.capabilities, "send_template": value}
        session.commit()


def _add_template(db_engine, setup, *, approval: str = "approved") -> str:
    template_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        session.add(
            MessageTemplate(
                tenant_id=setup["tenant"]["id"],
                id=template_id,
                connection_id=setup["connection_id"],
                external_id="tpl-worker-1",
                name="预约提醒",
                locale="zh_CN",
                template_version=3,
                approval=approval,
                body_schema={
                    "variables": {"name": {}},
                    "send_v1": {
                        "category": "utility",
                        "component": "body_text",
                        "parameters": [{"key": "name", "required": True}],
                    },
                },
            )
        )
        session.commit()
    return template_id


def _add_grant(db_engine, setup) -> str:
    grant_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        session.add(
            ConsentEvent(
                tenant_id=setup["tenant"]["id"],
                id=grant_id,
                contact_id=setup["contact_id"],
                channel="whatsapp",
                purpose="marketing",
                action="grant",
                source="test",
                evidence_ref="test-grant",
                policy_version="test",
                occurred_at=outbound._now(),
            )
        )
        session.commit()
    return grant_id


def _enqueue(client, setup, conversation, template_id, basis_id, db_engine) -> str:
    view, created = outbound.enqueue_template_message(
        setup["tenant"]["id"],
        setup["member_id"],
        conversation["id"],
        settings=client.app.state.settings,
        client_message_id=str(uuid.uuid4()),
        message_template_id=template_id,
        locale="zh_CN",
        variables={"name": "张三"},
        purpose="service",
        business_basis_type="inbound_reply",
        business_basis_id=basis_id,
    )
    assert created
    return view["id"]


def _message(db_engine, setup, message_id: str) -> Message:
    with Session(db_engine) as session:
        row = session.get(Message, (setup["tenant"]["id"], message_id))
        assert row is not None
        return row


def _env(client, conversation_setup, add_messages, db_engine):
    setup = conversation_setup
    conversation = _create_conversation(client, setup, db_engine)
    basis = add_messages(
        tenant_id=setup["tenant"]["id"],
        conversation_id=conversation["id"],
        connection_id=setup["connection_id"],
        rows=[(1, "inbound", "客户询问服务")],
    )[0]
    template_id = _add_template(db_engine, setup)
    _set_capability(db_engine, setup, "supported")
    message_id = _enqueue(
        client, setup, conversation, template_id, basis["id"], db_engine
    )
    return setup, conversation, basis, template_id, message_id


def test_template_dispatch_uses_send_template_and_no_quota(
    client, conversation_setup, add_messages, db_engine
):
    setup, _conversation, _basis, _template, message_id = _env(
        client, conversation_setup, add_messages, db_engine
    )
    adapter = _FakeTemplateAdapter()

    assert outbound.process_next_outbound(
        settings=client.app.state.settings, adapter=adapter
    )

    assert len(adapter.calls) == 1
    _instance, _recipient, template = adapter.calls[0]
    assert template.external_id == "tpl-worker-1"
    assert template.locale == "zh_CN"
    assert template.parameters == (("name", "张三"),)
    message = _message(db_engine, setup, message_id)
    assert message.status == "accepted"
    assert message.external_message_id == "wamid.tpl.1"
    with Session(db_engine) as session:
        reservations = session.execute(
            select(func.count())
            .select_from(QuotaReservation)
            .where(QuotaReservation.tenant_id == setup["tenant"]["id"])
        ).scalar_one()
    assert reservations == 0


def test_revoked_sender_cancels_with_code(
    client, conversation_setup, add_messages, db_engine
):
    setup, _conversation, _basis, _template, message_id = _env(
        client, conversation_setup, add_messages, db_engine
    )
    with Session(db_engine) as session:
        membership = session.get(Membership, (setup["tenant"]["id"], setup["member_id"]))
        membership.status = "removed"
        session.commit()
    adapter = _FakeTemplateAdapter()

    outbound.process_next_outbound(
        settings=client.app.state.settings, adapter=adapter
    )

    assert adapter.calls == []
    message = _message(db_engine, setup, message_id)
    assert message.status == "cancelled"
    assert message.error_code == "sender_permission_revoked"


def test_unapproved_template_fails_with_code(
    client, conversation_setup, add_messages, db_engine
):
    setup, _conversation, _basis, template_id, message_id = _env(
        client, conversation_setup, add_messages, db_engine
    )
    with Session(db_engine) as session:
        template = session.get(MessageTemplate, (setup["tenant"]["id"], template_id))
        template.approval = "rejected"
        session.commit()
    adapter = _FakeTemplateAdapter()

    outbound.process_next_outbound(
        settings=client.app.state.settings, adapter=adapter
    )

    assert adapter.calls == []
    message = _message(db_engine, setup, message_id)
    assert message.status == "failed"
    assert message.error_code == "template_not_approved"


def test_transport_unknown_does_not_resend(
    client, conversation_setup, add_messages, db_engine
):
    setup, _conversation, _basis, _template, message_id = _env(
        client, conversation_setup, add_messages, db_engine
    )
    adapter = _FakeTemplateAdapter(
        error=ProviderError("provider_timeout", http_status=503)
    )

    outbound.process_next_outbound(
        settings=client.app.state.settings, adapter=adapter
    )
    again = outbound.process_next_outbound(
        settings=client.app.state.settings, adapter=adapter
    )

    assert again is False
    assert len(adapter.calls) == 1
    message = _message(db_engine, setup, message_id)
    assert message.status == "unknown"
    assert message.error_code == "template_delivery_unknown"


def test_definite_rejection_is_failed(
    client, conversation_setup, add_messages, db_engine
):
    setup, _conversation, _basis, _template, message_id = _env(
        client, conversation_setup, add_messages, db_engine
    )
    adapter = _FakeTemplateAdapter(
        error=ProviderError("provider_bad_request", http_status=400)
    )

    outbound.process_next_outbound(
        settings=client.app.state.settings, adapter=adapter
    )

    message = _message(db_engine, setup, message_id)
    assert message.status == "failed"
    assert message.error_code == "template_provider_rejected"


def test_worker_blocks_future_withdraw_only_once_effective(
    client, conversation_setup, add_messages, db_engine, monkeypatch
):
    setup, _conversation, _basis, _template, message_id = _env(
        client, conversation_setup, add_messages, db_engine
    )
    future_withdraw_at = outbound._now() + timedelta(minutes=3)
    with Session(db_engine) as session:
        session.add(
            ConsentEvent(
                tenant_id=setup["tenant"]["id"],
                id=str(uuid.uuid4()),
                contact_id=setup["contact_id"],
                channel="whatsapp",
                purpose="marketing",
                action="withdraw",
                source="test",
                evidence_ref="future-withdraw",
                policy_version="test",
                occurred_at=future_withdraw_at,
            )
        )
        session.commit()
    adapter = _FakeTemplateAdapter()
    monkeypatch.setattr(
        outbound, "_now", lambda: future_withdraw_at + timedelta(seconds=1)
    )

    outbound.process_next_outbound(
        settings=client.app.state.settings, adapter=adapter
    )

    assert adapter.calls == []
    message = _message(db_engine, setup, message_id)
    assert message.status == "cancelled"
    assert message.error_code == "contact_suppressed"


def test_reply_bases_expose_template_bases(
    client, conversation_setup, add_messages, db_engine
):
    setup = conversation_setup
    conversation = _create_conversation(client, setup, db_engine)
    basis = add_messages(
        tenant_id=setup["tenant"]["id"],
        conversation_id=conversation["id"],
        connection_id=setup["connection_id"],
        rows=[(1, "inbound", "客户询问服务")],
    )[0]
    _set_capability(db_engine, setup, "supported")
    grant_id = _add_grant(db_engine, setup)

    response = client.get(
        f"/api/v1/conversations/{conversation['id']}/reply-bases"
    )

    assert response.status_code == 200, response.text
    template_bases = response.json()["data"]["template_bases"]
    assert template_bases is not None
    inbound = [row for row in template_bases if row["type"] == "inbound_reply"]
    marketing = [row for row in template_bases if row["type"] == "marketing_consent"]
    assert inbound and inbound[0]["id"] == basis["id"]
    assert inbound[0]["expires_at"] is not None
    assert inbound[0]["expires_at"].endswith(("Z", "+00:00"))
    assert [row["id"] for row in marketing] == [grant_id]
    # marketing grant 不过期字段：expires_at 显式 null（冻结稿只要求 type/id）。
    assert marketing[0]["expires_at"] is None


def test_disabled_connection_cancels_with_code(
    client, conversation_setup, add_messages, db_engine
):
    setup, _conversation, _basis, _template, message_id = _env(
        client, conversation_setup, add_messages, db_engine
    )
    with Session(db_engine) as session:
        connection = session.get(
            BusinessConnection, (setup["tenant"]["id"], setup["connection_id"])
        )
        connection.status = "disabled"
        session.commit()
    adapter = _FakeTemplateAdapter()

    outbound.process_next_outbound(
        settings=client.app.state.settings, adapter=adapter
    )

    assert adapter.calls == []
    message = _message(db_engine, setup, message_id)
    assert message.status == "cancelled"
    assert message.error_code == "connection_not_active"


def test_template_version_changed_fails_with_code(
    client, conversation_setup, add_messages, db_engine
):
    setup, _conversation, _basis, template_id, message_id = _env(
        client, conversation_setup, add_messages, db_engine
    )
    with Session(db_engine) as session:
        template = session.get(MessageTemplate, (setup["tenant"]["id"], template_id))
        template.template_version = 4
        session.commit()
    adapter = _FakeTemplateAdapter()

    outbound.process_next_outbound(
        settings=client.app.state.settings, adapter=adapter
    )

    assert adapter.calls == []
    message = _message(db_engine, setup, message_id)
    assert message.status == "failed"
    assert message.error_code == "template_version_changed"


def test_provider_empty_external_id_is_unknown_and_does_not_resend(
    client, conversation_setup, add_messages, db_engine
):
    setup, _conversation, _basis, _template, message_id = _env(
        client, conversation_setup, add_messages, db_engine
    )
    adapter = _FakeTemplateAdapter(result=ProviderSendResult(external_message_id=""))

    outbound.process_next_outbound(
        settings=client.app.state.settings, adapter=adapter
    )
    again = outbound.process_next_outbound(
        settings=client.app.state.settings, adapter=adapter
    )

    assert again is False
    assert len(adapter.calls) == 1
    message = _message(db_engine, setup, message_id)
    assert message.status == "unknown"
    assert message.error_code == "template_delivery_unknown"
