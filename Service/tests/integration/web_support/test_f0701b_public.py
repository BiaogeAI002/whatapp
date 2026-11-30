"""F07.01-B 公开访客最小闭环：真实 HTTP + 真实库。"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import func, select

from app import db
from app.modules.web_support import public_service
from app.modules.web_support.models import (
    VisitorConversation,
    VisitorMessage,
    VisitorReadCursor,
    VisitorSession,
    VisitorTab,
)

SITE = "site-f0701b"
ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture(autouse=True)
def _clean(clean_tables):
    return clean_tables


@pytest.fixture(autouse=True)
def _reset_limits():
    public_service.reset_rate_limits()
    yield
    public_service.reset_rate_limits()


@pytest.fixture()
def public_setup(make_tenant, monkeypatch):
    tenant = make_tenant()
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ENABLED", "true")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_TENANT_ID", tenant["id"])
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_SITE_SLUG", SITE)
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ISSUE_PER_MINUTE_PER_IP", "50")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ISSUE_PER_MINUTE_PER_SITE", "200")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_MESSAGE_PER_MINUTE", "100")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_READ_PER_MINUTE", "100")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_RESUME_PER_MINUTE", "100")
    return tenant


def _issue(client, tab_id=None):
    response = client.post(
        "/public/visitor-sessions",
        json={
            "site_slug": SITE,
            "tab_id": str(tab_id or uuid.uuid4()),
            "privacy_version": "v1",
        },
        headers=ORIGIN,
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _bearer(token):
    return {**ORIGIN, "Authorization": f"Bearer {token}"}


def _inquiry(client, token, text="你好", client_message_id=None):
    return client.post(
        "/public/inquiries",
        json={
            "client_message_id": str(client_message_id or uuid.uuid4()),
            "text": text,
        },
        headers=_bearer(token),
    )


def test_disabled_switch_returns_404_and_writes_nothing(client, db_engine, monkeypatch):
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ENABLED", "false")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_TENANT_ID", str(uuid.uuid4()))
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_SITE_SLUG", SITE)
    bad = client.post(
        "/public/visitor-sessions",
        json={"site_slug": SITE},
        headers=ORIGIN,
    )
    assert bad.status_code == 404
    assert bad.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    with db.session() as session:
        assert session.execute(
            select(func.count()).select_from(VisitorSession)
        ).scalar_one() == 0
        assert session.execute(
            select(func.count()).select_from(VisitorTab)
        ).scalar_one() == 0


def test_issue_session_bearer_and_resume_rotates_token(client, public_setup, db_engine):
    issued = _issue(client)
    token = issued["token"]
    assert len(token) == 43
    assert issued["token_type"] == "Bearer"
    with db.session() as session:
        tab = session.execute(select(VisitorTab)).scalars().one()
        assert tab.token_hash != token
        assert len(tab.token_hash) == 64

    resumed = client.post(
        "/public/visitor-sessions/resume",
        headers=_bearer(token),
    )
    assert resumed.status_code == 200, resumed.text
    new_token = resumed.json()["data"]["token"]
    assert new_token != token
    assert client.post(
        "/public/visitor-sessions/resume",
        headers=_bearer(token),
    ).status_code == 401
    assert client.post(
        "/public/visitor-sessions/resume",
        headers=_bearer(new_token),
    ).status_code == 200


def test_inquiry_creates_conversation_and_replays_same_message(
    client, public_setup, db_engine
):
    token = _issue(client)["token"]
    key = uuid.uuid4()
    first = _inquiry(client, token, text="第一条咨询", client_message_id=key)
    assert first.status_code == 201, first.text
    data = first.json()["data"]
    assert data["conversation"]["status"] == "open"
    assert data["conversation"]["last_message_seq"] == 1
    assert data["message"]["seq"] == 1
    replay = _inquiry(client, token, text="第一条咨询", client_message_id=key)
    assert replay.status_code == 200
    assert replay.json()["data"] == data
    conflict = _inquiry(client, token, text="换了正文", client_message_id=key)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    reuse = _inquiry(client, token, text="第二条")
    assert reuse.status_code == 200
    assert reuse.json()["data"]["message"]["seq"] == 2


def test_closed_conversation_starts_new_inquiry_with_previous_link(
    client, public_setup, db_engine
):
    token = _issue(client)["token"]
    first = _inquiry(client, token).json()["data"]["conversation"]
    with db.session() as session:
        row = session.get(VisitorConversation, (public_setup["id"], first["id"]))
        row.status = "closed"
        row.version += 1
        session.commit()
    second = _inquiry(client, token)
    assert second.status_code == 201
    conversation = second.json()["data"]["conversation"]
    assert conversation["id"] != first["id"]
    with db.session() as session:
        row = session.get(VisitorConversation, (public_setup["id"], conversation["id"]))
        assert row.previous_conversation_id == first["id"]


def test_cross_session_conversation_is_404(client, public_setup):
    token_a = _issue(client)["token"]
    token_b = _issue(client)["token"]
    conversation = _inquiry(client, token_a).json()["data"]["conversation"]
    assert client.get(
        f"/public/conversations/{conversation['id']}/messages",
        headers=_bearer(token_b),
    ).status_code == 404
    assert client.post(
        f"/public/conversations/{conversation['id']}/messages",
        json={"client_message_id": str(uuid.uuid4()), "text": "x"},
        headers=_bearer(token_b),
    ).status_code == 404
    assert client.post(
        f"/public/conversations/{conversation['id']}/read",
        json={"through_seq": 1},
        headers=_bearer(token_b),
    ).status_code == 404


def test_timeline_after_seq_and_message_replay(client, public_setup):
    token = _issue(client)["token"]
    conversation = _inquiry(client, token, text="m1").json()["data"]["conversation"]
    key = uuid.uuid4()
    sent = client.post(
        f"/public/conversations/{conversation['id']}/messages",
        json={"client_message_id": str(key), "text": "m2"},
        headers=_bearer(token),
    )
    assert sent.status_code == 201
    replay = client.post(
        f"/public/conversations/{conversation['id']}/messages",
        json={"client_message_id": str(key), "text": "m2"},
        headers=_bearer(token),
    )
    assert replay.status_code == 200
    timeline = client.get(
        f"/public/conversations/{conversation['id']}/messages?after_seq=1",
        headers=_bearer(token),
    )
    assert timeline.status_code == 200
    data = timeline.json()["data"]
    assert [m["seq"] for m in data["messages"]] == [2]
    assert data["next_after_seq"] is None


def test_read_through_seq_bounds_and_monotonic(client, public_setup):
    token = _issue(client)["token"]
    conversation = _inquiry(client, token).json()["data"]["conversation"]
    too_high = client.post(
        f"/public/conversations/{conversation['id']}/read",
        json={"through_seq": 2},
        headers=_bearer(token),
    )
    assert too_high.status_code == 422
    first = client.post(
        f"/public/conversations/{conversation['id']}/read",
        json={"through_seq": 1},
        headers=_bearer(token),
    )
    assert first.status_code == 200
    assert first.json()["data"]["read_seq"] == 1
    again = client.post(
        f"/public/conversations/{conversation['id']}/read",
        json={"through_seq": 1},
        headers=_bearer(token),
    )
    assert again.json()["data"]["read_seq"] == 1
    with db.session() as session:
        cursor = session.execute(select(VisitorReadCursor)).scalars().one()
        assert cursor.read_seq == 1


def test_closed_conversation_rejects_message_but_allows_read(
    client, public_setup
):
    token = _issue(client)["token"]
    conversation = _inquiry(client, token).json()["data"]["conversation"]
    with db.session() as session:
        row = session.get(VisitorConversation, (public_setup["id"], conversation["id"]))
        row.status = "closed"
        row.version += 1
        session.commit()
    rejected = client.post(
        f"/public/conversations/{conversation['id']}/messages",
        json={"client_message_id": str(uuid.uuid4()), "text": "closed"},
        headers=_bearer(token),
    )
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "STATE_CONFLICT"
    read = client.post(
        f"/public/conversations/{conversation['id']}/read",
        json={"through_seq": 1},
        headers=_bearer(token),
    )
    assert read.status_code == 200


def test_response_cache_control_and_no_internal_fields(client, public_setup):
    issued = client.post(
        "/public/visitor-sessions",
        json={"site_slug": SITE, "tab_id": str(uuid.uuid4()), "privacy_version": "v1"},
        headers=ORIGIN,
    )
    assert issued.headers["Cache-Control"] == "private, no-store"
    token = issued.json()["data"]["token"]
    conversation = _inquiry(client, token).json()["data"]["conversation"]
    timeline = client.get(
        f"/public/conversations/{conversation['id']}/messages",
        headers=_bearer(token),
    )
    assert timeline.headers["Cache-Control"] == "private, no-store"
    data = timeline.json()["data"]
    assert set(data["conversation"]) == {
        "id",
        "status",
        "last_message_seq",
        "last_message_at",
        "created_at",
    }
    for message in data["messages"]:
        assert set(message) == {"seq", "sender_type", "text", "occurred_at"}


def test_concurrent_same_client_message_id_creates_one_row(
    client, public_setup, db_engine
):
    token = _issue(client)["token"]
    conversation = _inquiry(client, token).json()["data"]["conversation"]
    key = str(uuid.uuid4())
    barrier = Barrier(2)

    def send():
        barrier.wait(timeout=10)
        return client.post(
            f"/public/conversations/{conversation['id']}/messages",
            json={"client_message_id": key, "text": "并发同 key"},
            headers=_bearer(token),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = [
            future.result(timeout=20)
            for future in [pool.submit(send), pool.submit(send)]
        ]
    assert sorted(r.status_code for r in responses) == [200, 201]
    with db.session() as session:
        assert session.execute(
            select(func.count())
            .select_from(VisitorMessage)
            .where(VisitorMessage.conversation_id == conversation["id"])
        ).scalar_one() == 2  # 首条咨询 + 1 条并发消息


def test_invalid_conversation_id_is_404_not_500(client, public_setup):
    """非法 conversation_id 与「不存在」同形 404：不落到 UUID 绑定层抛 500。"""

    token = _issue(client)["token"]
    listed = client.get(
        "/public/conversations/not-a-uuid/messages",
        headers=_bearer(token),
    )
    assert listed.status_code == 404
    assert listed.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    sent = client.post(
        "/public/conversations/not-a-uuid/messages",
        json={"client_message_id": str(uuid.uuid4()), "text": "x"},
        headers=_bearer(token),
    )
    assert sent.status_code == 404
    read = client.post(
        "/public/conversations/not-a-uuid/read",
        json={"through_seq": 1},
        headers=_bearer(token),
    )
    assert read.status_code == 404


def test_error_responses_carry_no_store(client, public_setup, monkeypatch):
    """公开面异常响应同样带 Cache-Control: private, no-store（含开关关闭的 404）。"""

    token = _issue(client)["token"]
    unauthorized = client.get(
        "/public/conversations/not-a-uuid/messages",
        headers=ORIGIN,
    )
    assert unauthorized.status_code == 401
    assert unauthorized.headers["Cache-Control"] == "private, no-store"

    not_found = client.get(
        "/public/conversations/not-a-uuid/messages",
        headers=_bearer(token),
    )
    assert not_found.status_code == 404
    assert not_found.headers["Cache-Control"] == "private, no-store"

    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ENABLED", "false")
    closed = client.post(
        "/public/visitor-sessions",
        json={"site_slug": SITE},
        headers=ORIGIN,
    )
    assert closed.status_code == 404
    assert closed.headers["Cache-Control"] == "private, no-store"


def test_site_mismatch_beats_body_validation(client, public_setup, db_engine):
    """站点判断必须早于 body 校验：错站点 + 非法字段仍是 404，且零写入。

    requestBody 改由 pydantic 模型声明后，站点守卫放在依赖里（依赖先于
    FastAPI 求解请求体执行），这条用例锁住该顺序不被后续重构反转。
    """

    bad = client.post(
        "/public/visitor-sessions",
        json={"site_slug": "not-configured", "tab_id": "not-a-uuid"},
        headers=ORIGIN,
    )
    assert bad.status_code == 404, bad.text
    assert bad.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    with db.session() as session:
        assert session.execute(
            select(func.count()).select_from(VisitorSession)
        ).scalar_one() == 0
