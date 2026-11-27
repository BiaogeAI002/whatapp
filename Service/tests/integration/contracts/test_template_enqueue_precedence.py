"""F06.02C: validate the first applicable gate and observe the queue after each request."""

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.conversations.models import Conversation, Message
from app.modules.message_templates.models import MessageTemplate
from tests.integration.conversations import conftest as fixtures
from tests.integration.conversations import test_template_outbound_enqueue_mysql as seeds

login_in_tenant = fixtures.login_in_tenant
seed_operator = fixtures.seed_operator
make_conversation_assets = fixtures.make_conversation_assets
conversation_setup = fixtures.conversation_setup
add_messages = fixtures.add_messages


def _queue(engine, tenant, conversation):
    with Session(engine) as session:
        seq = session.get(Conversation, (tenant, conversation)).last_message_seq
        ids = session.scalars(
            select(Message.id).where(
                Message.tenant_id == tenant,
                Message.conversation_id == conversation,
                Message.direction == "outbound",
            )
        ).all()
        return seq, set(ids)


def _reject(response, status, code, label):
    assert response.status_code == status, (label, response.text)
    assert response.json()["error"]["code"] == code, (label, response.text)


def test_service_gates_precede_later_failures_and_never_advance_queue(
    client,
    conversation_setup,
    add_messages,
    db_engine,
):
    setup = conversation_setup
    tid = setup["tenant"]["id"]
    conv = seeds._create_conversation(client, setup, db_engine)
    cid = conv["id"]
    inbound = add_messages(
        tenant_id=tid,
        conversation_id=cid,
        connection_id=setup["connection_id"],
        rows=[(1, "inbound", "synthetic service inquiry")],
    )[0]["id"]
    base = _queue(db_engine, tid, cid)
    template = seeds._add_template(client, setup, db_engine, approval="pending")
    payload = seeds._body(template_id=template, basis_id=inbound)

    def reject(body, status, code, label):
        _reject(seeds._send(client, setup, conv, body), status, code, label)
        assert _queue(db_engine, tid, cid) == base, label

    # Keep the service window closed and the template pending while testing earlier gates.
    with Session(db_engine) as session:
        session.get(Message, (tid, inbound)).occurred_at = seeds._now() - timedelta(days=7)
        session.commit()
    missing_id = str(uuid.uuid4())
    missing = dict(payload, message_template_id=missing_id)
    for field in (
        "client_message_id",
        "kind",
        "message_template_id",
        "locale",
        "variables",
        "purpose",
        "business_basis",
    ):
        reject({k: v for k, v in missing.items() if k != field}, 422, "VALIDATION_FAILED", field)
    for capability in (None, "unverified", "unsupported"):
        seeds._set_capability(client, setup, db_engine, capability)
        reject(missing, 409, "PROVIDER_CAPABILITY_UNSUPPORTED", capability)
    seeds._set_capability(client, setup, db_engine, "supported")
    reject(missing, 404, "RESOURCE_NOT_FOUND", "template absent")
    other_conn = dict(setup, connection_id=setup["secondary_connection_id"])
    foreign = seeds._add_template(client, other_conn, db_engine, approval="pending")
    reject(dict(payload, message_template_id=foreign), 422, "VALIDATION_FAILED", "cross connection")
    reject(payload, 422, "TEMPLATE_NOT_APPROVED", "pending")
    with Session(db_engine) as session:
        session.get(MessageTemplate, (tid, template)).approval = "approved"
        session.commit()
    reject(payload, 409, "SERVICE_WINDOW_CLOSED", "window closed")
    with Session(db_engine) as session:
        session.get(Message, (tid, inbound)).occurred_at = seeds._now()
        session.commit()
    accepted = seeds._send(client, setup, conv, payload)
    assert accepted.status_code == 202, accepted.text
    data = accepted.json()["data"]
    assert data["status"] == "queued" and data["message_template_id"] == template
    assert _queue(db_engine, tid, cid) == (base[0] + 1, base[1] | {data["id"]})


def test_marketing_basis_visibility_before_consent_and_only_latest_effective_grant_enqueues(
    client,
    conversation_setup,
    db_engine,
):
    setup = conversation_setup
    tid = setup["tenant"]["id"]
    conv = seeds._create_conversation(client, setup, db_engine)
    base = _queue(db_engine, tid, conv["id"])
    template = seeds._add_template(client, setup, db_engine, category="marketing")
    now = seeds._now()
    future = seeds._add_grant(client, setup, db_engine, occurred_at=now + timedelta(days=1))
    body = seeds._body(
        template_id=template, basis_id=future, basis_type="marketing_consent", purpose="marketing"
    )

    def reject(payload, status, code):
        _reject(seeds._send(client, setup, conv, payload), status, code, payload["business_basis"])
        assert _queue(db_engine, tid, conv["id"]) == base

    reject(
        dict(body, business_basis={"type": "inbound_reply", "id": future}), 422, "VALIDATION_FAILED"
    )
    reject(
        dict(body, business_basis={"type": "marketing_consent", "id": str(uuid.uuid4())}),
        404,
        "RESOURCE_NOT_FOUND",
    )  # Even with capability still unverified.
    seeds._set_capability(client, setup, db_engine, "supported")
    reject(body, 409, "CONSENT_MISSING")  # Visible reference, no effective grant.
    old = seeds._add_grant(client, setup, db_engine, occurred_at=now - timedelta(hours=2))
    current = seeds._add_grant(client, setup, db_engine, occurred_at=now - timedelta(hours=1))
    reject(
        dict(body, business_basis={"type": "marketing_consent", "id": old}), 409, "CONSENT_MISSING"
    )
    accepted = seeds._send(
        client, setup, conv, dict(body, business_basis={"type": "marketing_consent", "id": current})
    )
    assert accepted.status_code == 202, accepted.text
    data = accepted.json()["data"]
    assert data["status"] == "queued" and data["message_template_id"] == template
    assert _queue(db_engine, tid, conv["id"]) == (base[0] + 1, base[1] | {data["id"]})
