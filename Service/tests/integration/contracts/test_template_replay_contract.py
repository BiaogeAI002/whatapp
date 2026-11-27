"""F06.02C：模板发送幂等重放契约（重放返回原结果、不二次入队、先于可变闸门）。

断言口径取 `docs/api/API-CONTRACT.md` F06.02C 与发送事务段原文：
- 入队顺序：会话 404 → 依据可见性 404 → 幂等重放 → 外部收件人/连接/联系人 409
  → send_template 能力 409 → 模板 404/跨连接 422 → approval 422 → ... → 入队；
- 同一 client_message_id 与 intent_hash 返回原消息且不重复入队；
- 同一 ID 不同 hash 返回 409 STATE_CONFLICT。
"""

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


def _post(client, setup, conversation, body, key):
    return client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json=body,
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": setup["csrf"],
            "Idempotency-Key": key,
        },
    )


def _prepare(client, setup, add_messages, db_engine):
    conversation = seeds._create_conversation(client, setup, db_engine)
    basis = add_messages(
        tenant_id=setup["tenant"]["id"],
        conversation_id=conversation["id"],
        connection_id=setup["connection_id"],
        rows=[(1, "inbound", "客户询问服务")],
    )[0]["id"]
    seeds._set_capability(client, setup, db_engine, "supported")
    template = seeds._add_template(client, setup, db_engine)
    return conversation, template, seeds._body(template_id=template, basis_id=basis)


def test_same_key_same_payload_replays_original_message_without_second_enqueue(
    client, conversation_setup, add_messages, db_engine
):
    setup = conversation_setup
    tenant = setup["tenant"]["id"]
    conversation, _, body = _prepare(client, setup, add_messages, db_engine)
    key = "qa2-tpl-replay-same-0001"
    base = _queue(db_engine, tenant, conversation["id"])

    first = _post(client, setup, conversation, body, key)
    assert first.status_code == 202, first.text
    first_data = first.json()["data"]
    assert first_data["status"] == "queued"
    after_first = _queue(db_engine, tenant, conversation["id"])
    assert after_first == (base[0] + 1, base[1] | {first_data["id"]})

    second = _post(client, setup, conversation, body, key)
    assert second.status_code == 202, second.text
    assert second.json()["data"]["id"] == first_data["id"]
    assert _queue(db_engine, tenant, conversation["id"]) == after_first


def test_same_key_different_payload_conflicts_409_state_conflict(
    client, conversation_setup, add_messages, db_engine
):
    setup = conversation_setup
    tenant = setup["tenant"]["id"]
    conversation, _, body = _prepare(client, setup, add_messages, db_engine)
    key = "qa2-tpl-replay-diff-0002"

    first = _post(client, setup, conversation, body, key)
    assert first.status_code == 202, first.text
    after_first = _queue(db_engine, tenant, conversation["id"])

    changed = dict(body, variables={"name": "李四"})
    conflict = _post(client, setup, conversation, changed, key)
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["error"]["code"] == "STATE_CONFLICT", conflict.text
    assert _queue(db_engine, tenant, conversation["id"]) == after_first


def test_replay_hits_before_mutable_gates_and_ignores_pending_approval(
    client, conversation_setup, add_messages, db_engine
):
    setup = conversation_setup
    tenant = setup["tenant"]["id"]
    conversation, template, body = _prepare(client, setup, add_messages, db_engine)
    key = "qa2-tpl-replay-gate-0003"

    first = _post(client, setup, conversation, body, key)
    assert first.status_code == 202, first.text
    first_id = first.json()["data"]["id"]
    after_first = _queue(db_engine, tenant, conversation["id"])

    with Session(db_engine) as session:
        session.get(MessageTemplate, (tenant, template)).approval = "pending"
        session.commit()

    replay = _post(client, setup, conversation, body, key)
    assert replay.status_code == 202, replay.text
    assert replay.json()["data"]["id"] == first_id
    assert _queue(db_engine, tenant, conversation["id"]) == after_first
