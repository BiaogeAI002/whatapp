"""T06-A2F keyword API acceptance."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.modules.conversations.models import Conversation, Message
from app.modules.keywords.service import record_message_keyword_hits

ORIGIN = {"Origin": "http://testserver"}

# E5b：第二个请求里幂等表的事件序列（insert 尝试含失败、1062 只认 scope 唯一键）。
EXPECTED_EVENTS = {
    (False, False): [],
    (True, False): ["delete", "insert"],
    (False, True): ["insert", "1062"],
    (True, True): ["insert", "1062", "delete", "insert"],
}


def _headers(
    csrf: str,
    *,
    idempotency_key: str | None = None,
    version: int | None = None,
) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _create_rule(
    client,
    actor: dict,
    *,
    phrase: str = "报价",
    mode: str = "contains",
    key: str = "keyword-create-key",
):
    return client.post(
        "/api/v1/keyword-rules",
        json={"phrase": phrase, "mode": mode, "enabled": True},
        headers=_headers(actor["csrf"], idempotency_key=key),
    )


def _record_existing_messages(db_engine, tenant_id: str) -> dict[str, int]:
    with Session(db_engine) as session:
        messages = list(
            session.execute(
                select(Message)
                .where(Message.tenant_id == tenant_id)
                .order_by(Message.seq)
            ).scalars()
        )
        counts = {
            message.id: record_message_keyword_hits(session, message)
            for message in messages
        }
        session.commit()
        return counts


def _set_message_body(
    db_engine,
    tenant_id: str,
    message_id: str,
    body: str,
) -> None:
    with Session(db_engine) as session:
        message = session.get(Message, (tenant_id, message_id))
        assert message is not None
        message.body = body
        session.commit()


def _append_inbound_message(db_engine, keyword_setup, body: str) -> str:
    with Session(db_engine) as session:
        conversation = session.execute(
            select(Conversation)
            .where(
                Conversation.tenant_id == keyword_setup["tenant"]["id"],
                Conversation.id == keyword_setup["conversation_id"],
            )
            .with_for_update()
        ).scalar_one()
        conversation.last_message_seq += 1
        message = Message(
            tenant_id=keyword_setup["tenant"]["id"],
            conversation_id=conversation.id,
            connection_id=conversation.connection_id,
            seq=conversation.last_message_seq,
            direction="inbound",
            kind="text",
            body=body,
            external_message_id=f"keyword-message-{uuid.uuid4().hex}",
            occurred_at=datetime.now(UTC).replace(tzinfo=None),
        )
        session.add(message)
        session.flush()
        record_message_keyword_hits(session, message)
        session.commit()
        return message.id


def test_keyword_tables_and_lookup_indexes_exist(db_engine, migrated):
    names = set(inspect(db_engine).get_table_names())
    assert {
        "keyword_rules",
        "keyword_rule_versions",
        "keyword_hit_sequences",
        "keyword_hits",
        "keyword_view_baselines",
        "keyword_scan_runs",
    } <= names
    uniques = {
        row["name"]
        for row in inspect(db_engine).get_unique_constraints("keyword_hits")
    }
    assert "uq_keyword_hits_tenant_seq" in uniques
    message_indexes = {
        row["name"]: tuple(row["column_names"])
        for row in inspect(db_engine).get_indexes("messages")
    }
    assert message_indexes["ix_messages_tenant_occurred_id"] == (
        "tenant_id",
        "occurred_at",
        "id",
    )


def test_keyword_rules_require_scoped_permissions(client, keyword_setup):
    client.cookies.clear()
    assert client.get("/api/v1/keyword-rules").status_code == 401

    denied = keyword_setup["switch"](keyword_setup["actors"]["no_permission"])
    assert client.get("/api/v1/keyword-rules").status_code == 403
    assert _create_rule(client, denied, key="keyword-denied-create").status_code == 403

    reader = keyword_setup["switch"](keyword_setup["actors"]["reader"])
    assert client.get("/api/v1/keyword-rules").status_code == 200
    assert _create_rule(client, reader, key="keyword-reader-create").status_code == 403


def test_create_rule_is_idempotent_and_snapshots_version(client, keyword_setup):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    first = _create_rule(client, actor, key="keyword-same-create")
    replay = _create_rule(client, actor, key="keyword-same-create")
    changed = _create_rule(client, actor, phrase="不同", key="keyword-same-create")

    assert first.status_code == 201
    assert first.json()["data"]["rule_version"] == 1
    assert replay.status_code == 200
    assert replay.json()["data"]["id"] == first.json()["data"]["id"]
    assert changed.status_code == 409

    detail = client.get(
        f"/api/v1/keyword-rules/{first.json()['data']['id']}",
        headers=ORIGIN,
    )
    assert detail.status_code == 200
    assert detail.headers["etag"] == '"1"'


def test_create_rule_expired_idempotency_key_creates_new_rule(
    client,
    keyword_setup,
    db_engine,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    key = "keyword-expired-create"
    first = _create_rule(client, actor, phrase="过期幂等", key=key)
    assert first.status_code == 201, first.text
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE idempotency_records "
                "SET expires_at = UTC_TIMESTAMP(6) - INTERVAL 1 SECOND "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND operation='keyword_rule.create' AND `key`=:key"
            ),
            {"tenant": actor["tenant"]["id"], "key": key},
        )

    replay = _create_rule(client, actor, phrase="过期幂等", key=key)
    assert replay.status_code == 201, replay.text
    assert replay.json()["data"]["id"] != first.json()["data"]["id"]


@pytest.mark.parametrize(
    ("changed", "expired", "collision"),
    [
        pytest.param(False, False, False, id="live-same-lookup"),
        pytest.param(True, False, False, id="live-changed-lookup"),
        pytest.param(False, True, False, id="expired-same-lookup"),
        pytest.param(True, True, False, id="expired-changed-lookup"),
        pytest.param(False, False, True, id="live-same-readback"),
        pytest.param(True, False, True, id="live-changed-readback"),
        # E5b：过期记录在冲突回读里被删除后只重试一次创建，期望 201（原先返回 409）。
        pytest.param(False, True, True, id="expired-same-readback"),
        pytest.param(True, True, True, id="expired-changed-readback"),
    ],
)
def test_keyword_create_request_expiry(
    client, keyword_setup, request_record, verify_retry, force_collision_readback,
    count_idempotency_events, changed, expired, collision,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    key = "expiry-keyword-" + uuid.uuid4().hex
    phrase = "valid-first-" + uuid.uuid4().hex
    first = _create_rule(client, actor, phrase=phrase, key=key)
    assert first.status_code == 201
    scope = ("keyword_rule.create", key, actor["tenant"]["id"], actor["member_id"])
    assert request_record(*scope, expire=expired)[0] == first.json()["data"]["id"]
    with count_idempotency_events() as events, force_collision_readback(
        collision
    ) as observed:
        retry = _create_rule(client, actor, phrase=(phrase + "-other" if changed else phrase),
                             key=key)
    assert events == EXPECTED_EVENTS[(expired, collision)], events
    verify_retry(first, retry, 201 if expired else (409 if changed else 200),
                 collision=collision, observed=observed)
    if expired:
        assert request_record(*scope)[0] == retry.json()["data"]["id"]

def test_keyword_create_gives_up_after_one_retry(
    client, keyword_setup, request_record, force_collision_readback,
    count_idempotency_events,
):
    """预算耗尽：两次尝试仍无可回放赢家时走内部错误，不造 409、不发第三次。"""

    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    key = "expiry-keyword-budget-" + uuid.uuid4().hex
    phrase = "budget-first-" + uuid.uuid4().hex
    first = _create_rule(client, actor, phrase=phrase, key=key)
    assert first.status_code == 201
    scope = ("keyword_rule.create", key, actor["tenant"]["id"], actor["member_id"])
    original = request_record(*scope)[0]

    # 前四次幂等 SELECT 全读空：两次尝试都会撞唯一键、两次回读也看不到赢家。
    with count_idempotency_events() as events, force_collision_readback(True, misses=4):
        with pytest.raises(IntegrityError):
            _create_rule(client, actor, phrase=phrase + "-other", key=key)

    assert events.count("insert") == 2, events
    assert events.count("1062") == 2, events
    assert events.count("delete") == 0, events
    assert request_record(*scope)[0] == original


@pytest.mark.parametrize("readback", [False, True], ids=["lookup-path", "readback-path"])
def test_keyword_create_stale_idempotency_record_is_internal_error(
    client, db_engine, keyword_setup, request_record, force_collision_readback, readback,
):
    """存活幂等记录指向的关键词规则已不存在：数据不一致走 5xx，不伪装 409。"""

    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    key = "stale-keyword-" + uuid.uuid4().hex
    phrase = "stale-first-" + uuid.uuid4().hex
    first = _create_rule(client, actor, phrase=phrase, key=key)
    assert first.status_code == 201
    scope = ("keyword_rule.create", key, actor["tenant"]["id"], actor["member_id"])
    original = request_record(*scope)[0]
    bogus = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE idempotency_records SET resource_id = UNHEX(REPLACE(:rid,'-','')) "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND operation='keyword_rule.create' AND `key`=:key"
            ),
            {"rid": bogus, "tenant": actor["tenant"]["id"], "key": key},
        )
    assert request_record(*scope)[0] == bogus

    # readback=True 时首次读取被吞掉，只有 1062 回读能看到这条记录，覆盖第二条判断。
    with force_collision_readback(readback) as observed:
        replay = _create_rule(client, actor, phrase=phrase, key=key)

    assert replay.status_code == 500, replay.text
    assert replay.json()["error"]["code"] == "INTERNAL"
    # 幂等记录原样保留（不被删除、不被新建替换）：下一次重放仍走同一条判断。
    assert request_record(*scope)[0] == bogus
    assert request_record(*scope)[0] != original
    if readback:
        assert observed["duplicate_scope"] is True


def test_rule_patch_uses_cas_creates_version_and_delete_disables(
    client,
    keyword_setup,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = _create_rule(client, actor, key="keyword-cas-create")
    path = f"/api/v1/keyword-rules/{created.json()['data']['id']}"
    missing = client.patch(
        path,
        json={"phrase": "询价"},
        headers=_headers(actor["csrf"]),
    )
    stale = client.patch(
        path,
        json={"phrase": "询价"},
        headers=_headers(actor["csrf"], version=99),
    )
    updated = client.patch(
        path,
        json={"phrase": "询价", "mode": "exact"},
        headers=_headers(actor["csrf"], version=1),
    )
    disabled = client.delete(
        path,
        headers=_headers(actor["csrf"], version=2),
    )
    detail = client.get(path, headers=ORIGIN)

    assert missing.status_code == 428
    assert stale.status_code == 409
    assert updated.status_code == 200
    assert updated.json()["data"]["rule_version"] == 2
    assert updated.headers["etag"] == '"2"'
    assert disabled.status_code == 204
    assert detail.json()["data"]["enabled"] is False
    assert detail.json()["data"]["version"] == 3


def test_rule_patch_rejects_empty_or_null_changes(client, keyword_setup):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = _create_rule(client, actor, key="keyword-empty-patch-create")
    path = f"/api/v1/keyword-rules/{created.json()['data']['id']}"
    empty = client.patch(
        path,
        json={},
        headers=_headers(actor["csrf"], version=1),
    )
    null_phrase = client.patch(
        path,
        json={"phrase": None},
        headers=_headers(actor["csrf"], version=1),
    )
    assert empty.status_code == 422
    assert null_phrase.status_code == 422


def test_other_tenant_rule_is_hidden(client, keyword_setup):
    other = keyword_setup["switch"](keyword_setup["actors"]["other_tenant"])
    created = _create_rule(
        client,
        other,
        phrase="其他租户",
        key="keyword-other-create",
    )
    keyword_setup["switch"](keyword_setup["actors"]["writer"])
    detail = client.get(
        f"/api/v1/keyword-rules/{created.json()['data']['id']}",
        headers=ORIGIN,
    )
    assert detail.status_code == 404


def test_keyword_rule_openapi_is_m_only_and_requires_preconditions():
    schema = create_app(Settings(app_env="test")).openapi()
    collection = schema["paths"]["/api/v1/keyword-rules"]
    detail = schema["paths"]["/api/v1/keyword-rules/{id}"]
    for operation in (
        collection["get"],
        collection["post"],
        detail["get"],
        detail["patch"],
        detail["delete"],
    ):
        assert operation["security"] == [{"M": []}]
    assert "Idempotency-Key" in {
        item["name"] for item in collection["post"]["parameters"]
    }
    assert "If-Match" in {
        item["name"] for item in detail["patch"]["parameters"]
    }
    for path in (
        "/api/v1/keyword-monitor/summary",
        "/api/v1/keyword-hits",
        "/api/v1/keyword-view-baselines",
        "/api/v1/keyword-scans",
        "/api/v1/keyword-scans/{id}",
    ):
        for operation in schema["paths"][path].values():
            assert operation["security"] == [{"M": []}]


def test_exact_contains_and_message_redelivery_are_idempotent(
    client,
    db_engine,
    keyword_setup,
):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    exact = _create_rule(
        client,
        actor,
        phrase="请报价",
        mode="exact",
        key="keyword-exact-create",
    )
    contains = _create_rule(
        client,
        actor,
        phrase="报价",
        mode="contains",
        key="keyword-contains-create",
    )
    assert exact.status_code == 201
    assert contains.status_code == 201

    first_pass = _record_existing_messages(
        db_engine,
        keyword_setup["tenant"]["id"],
    )
    replay = _record_existing_messages(
        db_engine,
        keyword_setup["tenant"]["id"],
    )

    assert list(first_pass.values()) == [2, 1]
    assert list(replay.values()) == [0, 0]
    hits = client.get(
        "/api/v1/keyword-hits",
        params={"limit": 100},
        headers=ORIGIN,
    )
    assert hits.status_code == 200
    assert len(hits.json()["data"]) == 3
    assert {row["rule_version"] for row in hits.json()["data"]} == {1}


def test_disabled_rule_stops_new_matching(client, db_engine, keyword_setup):
    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = _create_rule(
        client,
        actor,
        phrase="请报价",
        mode="exact",
        key="keyword-disabled-create",
    )
    rule = created.json()["data"]
    disabled = client.delete(
        f"/api/v1/keyword-rules/{rule['id']}",
        headers=_headers(actor["csrf"], version=rule["version"]),
    )
    assert disabled.status_code == 204

    _append_inbound_message(db_engine, keyword_setup, "请报价")

    hits = client.get(
        "/api/v1/keyword-hits",
        params={"limit": 100},
        headers=ORIGIN,
    )
    assert hits.status_code == 200
    assert hits.json()["data"] == []


def test_member_baselines_are_independent_and_only_post_advances(
    client,
    db_engine,
    keyword_setup,
):
    writer = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = _create_rule(
        client,
        writer,
        phrase="报价",
        mode="contains",
        key="keyword-baseline-create",
    )
    assert created.status_code == 201
    _record_existing_messages(db_engine, keyword_setup["tenant"]["id"])

    writer_before = client.get("/api/v1/keyword-monitor/summary", headers=ORIGIN)
    writer_refresh = client.get("/api/v1/keyword-monitor/summary", headers=ORIGIN)
    assert writer_before.json()["data"]["new_count"] == 2
    assert writer_refresh.json()["data"]["baseline_seq"] == 0

    captured = client.post(
        "/api/v1/keyword-view-baselines",
        json={},
        headers=_headers(writer["csrf"]),
    )
    assert captured.status_code == 200
    assert captured.json()["data"] == {"baseline_seq": 2, "version": 1}
    writer_after = client.get("/api/v1/keyword-monitor/summary", headers=ORIGIN)
    assert writer_after.json()["data"]["new_count"] == 0

    keyword_setup["switch"](keyword_setup["actors"]["reader"])
    reader_refresh = client.get("/api/v1/keyword-monitor/summary", headers=ORIGIN)
    reader_hits = client.get(
        "/api/v1/keyword-hits",
        params={"only_new": True, "limit": 100},
        headers=ORIGIN,
    )
    assert reader_refresh.json()["data"]["baseline_seq"] == 0
    assert reader_refresh.json()["data"]["new_count"] == 2
    assert len(reader_hits.json()["data"]) == 2

    keyword_setup["switch"](writer)
    writer_hits = client.get(
        "/api/v1/keyword-hits",
        params={"only_new": True, "limit": 100},
        headers=ORIGIN,
    )
    assert writer_hits.json()["data"] == []


def test_literal_filters_and_message_read_permission(
    client,
    db_engine,
    keyword_setup,
):
    first, second = keyword_setup["messages"]
    _set_message_body(
        db_engine,
        keyword_setup["tenant"]["id"],
        first["id"],
        "100%_报价",
    )
    _set_message_body(
        db_engine,
        keyword_setup["tenant"]["id"],
        second["id"],
        "plain",
    )
    with Session(db_engine) as session:
        conversation = session.get(
            Conversation,
            (keyword_setup["tenant"]["id"], keyword_setup["conversation_id"]),
        )
        assert conversation is not None
        conversation.external_chat_id = "chat_%_literal@s.whatsapp.net"
        session.commit()

    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = _create_rule(
        client,
        actor,
        phrase="报价",
        mode="contains",
        key="keyword-literal-create",
    )
    assert created.status_code == 201
    _record_existing_messages(db_engine, keyword_setup["tenant"]["id"])

    content = client.get(
        "/api/v1/keyword-hits",
        params={"content_query": "%", "limit": 100},
        headers=ORIGIN,
    )
    chat = client.get(
        "/api/v1/keyword-hits",
        params={"chat_id_query": "_", "limit": 100},
        headers=ORIGIN,
    )
    assert content.status_code == 200
    assert [row["message_id"] for row in content.json()["data"]] == [first["id"]]
    assert content.json()["data"][0]["body_preview"] == "100%_报价"
    assert [row["message_id"] for row in chat.json()["data"]] == [first["id"]]

    keyword_setup["switch"](keyword_setup["actors"]["hits_only"])
    denied = client.get(
        "/api/v1/keyword-hits",
        params={"content_query": "报价"},
        headers=ORIGIN,
    )
    allowed = client.get(
        "/api/v1/keyword-hits",
        params={"limit": 100},
        headers=ORIGIN,
    )
    assert denied.status_code == 403
    assert allowed.status_code == 200
    assert allowed.json()["data"][0]["body_preview"] is None


def test_delete_keyword_rule_without_if_match_is_428(client, keyword_setup):
    """DELETE /keyword-rules/{id} 缺 If-Match → 428；带正确版本则不是 428。"""

    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = _create_rule(client, actor, key="keyword-428-delete")
    path = f"/api/v1/keyword-rules/{created.json()['data']['id']}"

    missing = client.delete(path, headers=_headers(actor["csrf"]))
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.delete(path, headers=_headers(actor["csrf"], version=1))
    assert with_version.status_code != 428, with_version.text
    assert with_version.status_code == 204, with_version.text


def test_disable_keyword_rule_with_stale_if_match_is_409(client, keyword_setup):
    """DELETE /keyword-rules/{id} 带过期 If-Match → 409 STATE_CONFLICT。

    来源 keywords/service.py:1095：版本比较在 `enabled` 判定之前，是这条 DELETE
    唯一的 409 出口；换成当前版本 1 必须 204。
    """

    actor = keyword_setup["switch"](keyword_setup["actors"]["writer"])
    created = _create_rule(client, actor, key="keyword-delete-stale-create")
    path = f"/api/v1/keyword-rules/{created.json()['data']['id']}"

    stale = client.delete(path, headers=_headers(actor["csrf"], version=99))
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "STATE_CONFLICT"

    current = client.delete(path, headers=_headers(actor["csrf"], version=1))
    assert current.status_code == 204, current.text
