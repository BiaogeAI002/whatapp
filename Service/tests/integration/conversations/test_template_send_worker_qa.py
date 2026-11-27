"""F06.02C P2: persisted template intents, dispatch and no-resend regressions."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderError, ProviderSendResult
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import Message, QuotaReservation
from app.modules.message_templates.models import MessageTemplate
from app.workers.message_worker import run_once


class RecordingTemplateAdapter:
    """Always injected directly into the worker; no network or provider factory."""

    def __init__(self, *, external_id="wamid.qa-template", timeout=False):
        self.external_id = external_id
        self.timeout = timeout
        self.calls = []

    def send_template(self, *args, **kwargs):
        # P2 owns the typed payload signature; record the dispatch independently.
        self.calls.append("template")
        if self.timeout:
            raise ProviderError("provider_request_failed_408", http_status=408)
        return ProviderSendResult(external_message_id=self.external_id)

    def send_text(self, *args, **kwargs):
        self.calls.append("text")
        raise AssertionError("template must not fall back to text")

    def send_media(self, *args, **kwargs):
        self.calls.append("media")
        raise AssertionError("template must not fall back to media")


def _assert_message(db_engine, tenant_id, message_id, *, status, code=None, external_id=None):
    with Session(db_engine) as session:
        message = session.get(Message, (tenant_id, message_id))
        assert message is not None
        assert message.kind == "template"
        assert message.status == status
        assert message.error_code == code
        assert message.external_message_id == external_id
        reservation = session.scalars(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == tenant_id,
                QuotaReservation.operation_id == message_id,
            )
        ).first()
        assert reservation is None


@pytest.fixture()
def queued_template(client, outbound_ready, db_engine):
    setup = outbound_ready
    tenant_id = setup["tenant"]["id"]
    connection_id = setup["connection_id"]
    template_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        connection = session.get(BusinessConnection, (tenant_id, connection_id))
        assert connection is not None
        provider = session.get(ProviderConfig, (tenant_id, connection.provider_config_id))
        assert provider is not None
        provider.capabilities = {**(provider.capabilities or {}), "send_template": "supported"}
        session.add(
            MessageTemplate(
                tenant_id=tenant_id,
                id=template_id,
                connection_id=connection_id,
                external_id="qa-service-template",
                name="预约提醒",
                locale="zh_CN",
                template_version=3,
                approval="approved",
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

    response = client.post(
        f"/api/v1/conversations/{setup['conversation']['id']}/messages",
        json={
            "kind": "template",
            "client_message_id": str(uuid.uuid4()),
            "message_template_id": template_id,
            "locale": "zh_CN",
            "variables": {"name": "测试客户"},
            "purpose": "service",
            "business_basis": {"type": "inbound_reply", "id": setup["basis_id"]},
        },
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": setup["csrf"],
            "Idempotency-Key": uuid.uuid4().hex,
        },
    )
    assert response.status_code == 202, response.text
    message = response.json()["data"]
    assert message["kind"] == "template"
    assert message["status"] == "queued"
    _assert_message(db_engine, tenant_id, message["id"], status="queued")
    return tenant_id, connection_id, template_id, message["id"]


def test_worker_dispatches_enqueued_message_only_as_template(client, db_engine, queued_template):
    tenant_id, _, _, message_id = queued_template
    adapter = RecordingTemplateAdapter()

    assert run_once(settings=client.app.state.settings, adapter=adapter) is True

    assert adapter.calls == ["template"]
    _assert_message(
        db_engine, tenant_id, message_id, status="accepted", external_id="wamid.qa-template"
    )


def test_worker_cancels_template_when_connection_is_disabled(client, db_engine, queued_template):
    tenant_id, connection_id, _, message_id = queued_template
    with Session(db_engine) as session:
        connection = session.get(BusinessConnection, (tenant_id, connection_id))
        assert connection is not None
        connection.status = "disabled"
        session.commit()
    adapter = RecordingTemplateAdapter()

    assert run_once(settings=client.app.state.settings, adapter=adapter) is True

    assert adapter.calls == []
    _assert_message(
        db_engine,
        tenant_id,
        message_id,
        status="cancelled",
        code="connection_not_active",
    )


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        pytest.param("approval", "disabled", "template_not_approved", id="disabled"),
        pytest.param("template_version", 4, "template_version_changed", id="version-changed"),
    ],
)
def test_worker_fails_when_queued_template_changes(
    client, db_engine, queued_template, field, value, code
):
    tenant_id, _, template_id, message_id = queued_template
    with Session(db_engine) as session:
        template = session.get(MessageTemplate, (tenant_id, template_id))
        assert template is not None
        setattr(template, field, value)
        session.commit()
    adapter = RecordingTemplateAdapter()

    assert run_once(settings=client.app.state.settings, adapter=adapter) is True

    assert adapter.calls == []
    _assert_message(db_engine, tenant_id, message_id, status="failed", code=code)


@pytest.mark.parametrize("outcome", ["timeout", "missing-external-id"])
def test_worker_keeps_uncertain_template_unknown_and_does_not_resend(
    client, db_engine, queued_template, outcome
):
    tenant_id, _, _, message_id = queued_template
    adapter = RecordingTemplateAdapter(external_id="", timeout=outcome == "timeout")
    settings = client.app.state.settings

    assert run_once(settings=settings, adapter=adapter) is True
    assert adapter.calls == ["template"]
    _assert_message(
        db_engine, tenant_id, message_id, status="unknown", code="template_delivery_unknown"
    )

    restarted_adapter = RecordingTemplateAdapter()
    assert run_once(settings=settings, adapter=restarted_adapter) is False
    assert restarted_adapter.calls == []
    _assert_message(
        db_engine, tenant_id, message_id, status="unknown", code="template_delivery_unknown"
    )
