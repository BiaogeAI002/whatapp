"""F06.02C T1：模板发送入队、校验与幂等（P0 冻结稿 §3）。"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.contacts.models import ConsentEvent
from app.modules.contacts.service import create_consent
from app.modules.conversations import outbound
from app.modules.conversations.models import (
    Contact,
    Conversation,
    Message,
    QuotaReservation,
)
from app.modules.message_templates.models import MessageTemplate

ORIGIN = {"Origin": "http://testserver"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _headers(csrf: str) -> dict[str, str]:
    return {
        **ORIGIN,
        "X-CSRF-Token": csrf,
        "Idempotency-Key": uuid.uuid4().hex,
    }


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
            "Idempotency-Key": "template-conversation-create",
        },
    )
    assert created.status_code in (200, 201), created.text
    conversation = created.json()["data"]
    with Session(db_engine) as session:
        row = session.get(Conversation, (setup["tenant"]["id"], conversation["id"]))
        row.external_chat_id = "8613800000000@s.whatsapp.net"
        session.commit()
    return conversation


def _set_capability(client, setup, db_engine, value: str | None) -> None:
    with Session(db_engine) as session:
        connection = session.get(
            BusinessConnection,
            (setup["tenant"]["id"], setup["connection_id"]),
        )
        provider = session.get(
            ProviderConfig,
            (setup["tenant"]["id"], connection.provider_config_id),
        )
        capabilities = dict(provider.capabilities or {})
        if value is None:
            capabilities.pop("send_template", None)
        else:
            capabilities["send_template"] = value
        provider.capabilities = capabilities
        session.commit()


def _add_template(
    client,
    setup,
    db_engine,
    *,
    approval: str = "approved",
    locale: str = "zh_CN",
    category: str = "utility",
    external_id: str | None = "tpl-service-1",
) -> str:
    template_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        session.add(
            MessageTemplate(
                tenant_id=setup["tenant"]["id"],
                id=template_id,
                connection_id=setup["connection_id"],
                external_id=external_id,
                name="预约提醒",
                locale=locale,
                template_version=3,
                approval=approval,
                body_schema={
                    "variables": {"name": {}},
                    "send_v1": {
                        "category": category,
                        "component": "body_text",
                        "parameters": [{"key": "name", "required": True}],
                    },
                },
            )
        )
        session.commit()
    return template_id


def _add_grant(client, setup, db_engine, *, occurred_at=None) -> str:
    consent_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        session.add(
            ConsentEvent(
                tenant_id=setup["tenant"]["id"],
                id=consent_id,
                contact_id=setup["contact_id"],
                channel="whatsapp",
                purpose="marketing",
                action="grant",
                source="test",
                evidence_ref="test-grant",
                policy_version="test",
                occurred_at=occurred_at or _now(),
            )
        )
        session.commit()
    return consent_id


def _body(
    *,
    template_id: str,
    basis_id: str,
    basis_type: str = "inbound_reply",
    purpose: str = "service",
    locale: str = "zh_CN",
    variables: dict[str, str] | None = None,
    client_message_id: str | None = None,
) -> dict:
    return {
        "client_message_id": client_message_id or str(uuid.uuid4()),
        "kind": "template",
        "message_template_id": template_id,
        "locale": locale,
        "variables": {"name": "张三"} if variables is None else variables,
        "purpose": purpose,
        "business_basis": {"type": basis_type, "id": basis_id},
    }


def _send(client, setup, conversation, body, csrf=None):
    return client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json=body,
        headers=_headers(csrf or setup["csrf"]),
    )


def test_service_template_enqueues_without_quota(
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
    template_id = _add_template(client, setup, db_engine)
    _set_capability(client, setup, db_engine, "supported")

    response = _send(
        client,
        setup,
        conversation,
        _body(template_id=template_id, basis_id=basis["id"]),
    )

    assert response.status_code == 202, response.text
    data = response.json()["data"]
    assert data["kind"] == "template"
    assert data["message_template_id"] == template_id
    assert data["template_version"] == 3
    assert data["locale"] == "zh_CN"
    assert data["body"] is None
    with Session(db_engine) as session:
        message = session.get(Message, (setup["tenant"]["id"], data["id"]))
        assert message is not None
        assert message.kind == "template"
        assert message.variables_hash is not None
        assert "张三" not in str(message.variables_json)
        reservations = session.execute(
            select(func.count()).select_from(QuotaReservation).where(
                QuotaReservation.tenant_id == setup["tenant"]["id"]
            )
        ).scalar_one()
        assert reservations == 0


def test_template_replay_returns_same_message(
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
    template_id = _add_template(client, setup, db_engine)
    _set_capability(client, setup, db_engine, "supported")
    body = _body(template_id=template_id, basis_id=basis["id"])

    first = _send(client, setup, conversation, body)
    second = _send(client, setup, conversation, body)

    assert first.status_code == 202 and second.status_code == 202
    assert first.json()["data"]["id"] == second.json()["data"]["id"]


def test_template_capability_gate_returns_409(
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
    template_id = _add_template(client, setup, db_engine)
    _set_capability(client, setup, db_engine, None)

    response = _send(
        client,
        setup,
        conversation,
        _body(template_id=template_id, basis_id=basis["id"]),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROVIDER_CAPABILITY_UNSUPPORTED"


def test_unapproved_template_returns_422(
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
    template_id = _add_template(client, setup, db_engine, approval="pending")
    _set_capability(client, setup, db_engine, "supported")

    response = _send(
        client,
        setup,
        conversation,
        _body(template_id=template_id, basis_id=basis["id"]),
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "TEMPLATE_NOT_APPROVED"


def test_marketing_requires_current_grant(
    client, conversation_setup, add_messages, db_engine
):
    setup = conversation_setup
    conversation = _create_conversation(client, setup, db_engine)
    template_id = _add_template(client, setup, db_engine, category="marketing")
    _set_capability(client, setup, db_engine, "supported")

    missing = _send(
        client,
        setup,
        conversation,
        _body(
            template_id=template_id,
            basis_id=str(uuid.uuid4()),
            basis_type="marketing_consent",
            purpose="marketing",
        ),
    )
    assert missing.status_code == 404  # 不可见依据

    grant_id = _add_grant(client, setup, db_engine)
    accepted = _send(
        client,
        setup,
        conversation,
        _body(
            template_id=template_id,
            basis_id=grant_id,
            basis_type="marketing_consent",
            purpose="marketing",
        ),
    )
    assert accepted.status_code == 202, accepted.text


def test_service_window_closed_returns_409(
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
    template_id = _add_template(client, setup, db_engine)
    _set_capability(client, setup, db_engine, "supported")
    with Session(db_engine) as session:
        message = session.get(Message, (setup["tenant"]["id"], basis["id"]))
        message.occurred_at = _now() - timedelta(hours=25)
        session.commit()

    response = _send(
        client,
        setup,
        conversation,
        _body(template_id=template_id, basis_id=basis["id"]),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SERVICE_WINDOW_CLOSED"


def test_basis_must_belong_to_same_connection(
    client, conversation_setup, add_messages, db_engine
):
    setup = conversation_setup
    conversation = _create_conversation(client, setup, db_engine)
    basis = add_messages(
        tenant_id=setup["tenant"]["id"],
        conversation_id=conversation["id"],
        connection_id=setup["secondary_connection_id"],
        rows=[(1, "inbound", "错连接入站")],
    )[0]
    template_id = _add_template(client, setup, db_engine)
    _set_capability(client, setup, db_engine, "supported")

    response = _send(
        client,
        setup,
        conversation,
        _body(template_id=template_id, basis_id=basis["id"]),
    )
    assert response.status_code == 404

    reply_bases = client.get(
        f"/api/v1/conversations/{conversation['id']}/reply-bases"
    ).json()["data"]
    # text/media 的 bases 列表行为不变；模板依据列表必须排除跨连接入站。
    assert basis["id"] not in {
        row["id"] for row in (reply_bases.get("template_bases") or [])
    }


def test_marketing_ignores_not_yet_effective_grant(
    client, conversation_setup, add_messages, db_engine
):
    setup = conversation_setup
    conversation = _create_conversation(client, setup, db_engine)
    template_id = _add_template(client, setup, db_engine, category="marketing")
    _set_capability(client, setup, db_engine, "supported")
    effective = _add_grant(
        client, setup, db_engine, occurred_at=_now() - timedelta(hours=1)
    )
    future = _add_grant(
        client, setup, db_engine, occurred_at=_now() + timedelta(minutes=3)
    )

    reply_bases = client.get(
        f"/api/v1/conversations/{conversation['id']}/reply-bases"
    ).json()["data"]["template_bases"]
    assert reply_bases is not None
    assert {row["id"] for row in reply_bases} == {effective}

    response = _send(
        client,
        setup,
        conversation,
        _body(
            template_id=template_id,
            basis_id=future,
            basis_type="marketing_consent",
            purpose="marketing",
        ),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONSENT_MISSING"

    accepted = _send(
        client,
        setup,
        conversation,
        _body(
            template_id=template_id,
            basis_id=effective,
            basis_type="marketing_consent",
            purpose="marketing",
        ),
    )
    assert accepted.status_code == 202, accepted.text


def test_future_withdraw_blocks_only_once_effective(
    client, conversation_setup, add_messages, db_engine, monkeypatch
):
    setup = conversation_setup
    conversation = _create_conversation(client, setup, db_engine)
    basis = add_messages(
        tenant_id=setup["tenant"]["id"],
        conversation_id=conversation["id"],
        connection_id=setup["connection_id"],
        rows=[(1, "inbound", "客户询问服务")],
    )[0]
    template_id = _add_template(client, setup, db_engine)
    _set_capability(client, setup, db_engine, "supported")
    current = _now()
    future_withdraw_at = current + timedelta(minutes=3)

    # 共享抑制位保持原语义：未来撤回落库即置位（方向保守），text/media 提前拦。
    create_consent(
        setup["tenant"]["id"],
        setup["contact_id"],
        channel="whatsapp",
        purpose="marketing",
        action="withdraw",
        source="member_request",
        evidence_ref="future-withdraw",
        policy_version="test",
        occurred_at=future_withdraw_at,
    )
    with Session(db_engine) as session:
        contact = session.get(
            Contact, (setup["tenant"]["id"], setup["contact_id"])
        )
        assert contact is not None
        assert contact.suppressed is True

    # 模板路径与共享列解耦：生效前仍认当前 grant，名单和入队都不受影响。
    before = client.get(
        f"/api/v1/conversations/{conversation['id']}/reply-bases"
    ).json()["data"]
    assert before["connection_ready"] is False
    assert before["template_bases"] is not None
    assert {row["id"] for row in before["template_bases"]} == {basis["id"]}
    accepted = _send(
        client,
        setup,
        conversation,
        _body(template_id=template_id, basis_id=basis["id"]),
    )
    assert accepted.status_code == 202, accepted.text

    # 到点后不补写任何同意事件：同一时点的决策侧判定开始拦截。
    effective_at = future_withdraw_at + timedelta(seconds=1)
    monkeypatch.setattr(outbound, "_now", lambda: effective_at)
    after = client.get(
        f"/api/v1/conversations/{conversation['id']}/reply-bases"
    ).json()["data"]
    # text/media 的 ready 语义不变（仍读共享列）；模板名单按生效口径清空。
    assert after["connection_ready"] is False
    assert after["template_bases"] is None
    blocked = _send(
        client,
        setup,
        conversation,
        _body(template_id=template_id, basis_id=basis["id"]),
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "STATE_CONFLICT"


def test_privacy_erasure_still_hard_blocks_template(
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
    template_id = _add_template(client, setup, db_engine)
    _set_capability(client, setup, db_engine, "supported")
    with Session(db_engine) as session:
        # 隐私擦除同时置 suppressed 与 erased_at；模板解耦共享列后仍须硬拒绝。
        contact = session.get(Contact, (setup["tenant"]["id"], setup["contact_id"]))
        contact.suppressed = True
        contact.erased_at = _now()
        session.commit()

    response = _send(
        client,
        setup,
        conversation,
        _body(template_id=template_id, basis_id=basis["id"]),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "STATE_CONFLICT"


def test_service_window_is_configurable(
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
    template_id = _add_template(client, setup, db_engine)
    _set_capability(client, setup, db_engine, "supported")
    with Session(db_engine) as session:
        message = session.get(Message, (setup["tenant"]["id"], basis["id"]))
        message.occurred_at = _now() - timedelta(hours=2)
        session.commit()
    settings = client.app.state.settings
    original = settings.template_service_window_hours
    object.__setattr__(settings, "template_service_window_hours", 1)
    try:
        response = _send(
            client,
            setup,
            conversation,
            _body(template_id=template_id, basis_id=basis["id"]),
        )
    finally:
        object.__setattr__(settings, "template_service_window_hours", original)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SERVICE_WINDOW_CLOSED"
