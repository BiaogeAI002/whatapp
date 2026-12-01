"""AC07.01 网站访客咨询最小闭环（QA2 独立验收，F07.01-B）。

真实 HTTP（TestClient，不 mock transport）+ 真实 MySQL(_test)。
覆盖签发/首咨/发消息/时间线/已读/默认关闭零写入/客服转人工/不越界，
以及并发同 key 单行。三条必红反例由定向改产品代码后跑本文件对应用例验证。
"""

import hashlib
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, text

from app import db
from app.modules.conversations.models import (
    Contact,
    Conversation,
    Message,
    QuotaBucket,
)
from app.modules.identity import security as sec
from app.modules.web_support import public_service
from app.modules.web_support.models import (
    VisitorConversation,
    VisitorMessage,
    VisitorReadCursor,
    VisitorSession,
    VisitorTab,
)

SITE = "qa-ac0701-site"
ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture(autouse=True)
def _clean(clean_tables):
    return clean_tables


@pytest.fixture(autouse=True)
def _reset_limits():
    public_service.reset_rate_limits()
    yield
    public_service.reset_rate_limits()


def _seed_role(db_engine, tenant_id, member_id, codes):
    now = datetime.now(UTC).replace(tzinfo=None)
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:role,'-','')),"
                ":now,:now,1,:name,1)"
            ),
            {
                "tenant": tenant_id,
                "role": role_id,
                "now": now,
                "name": f"qa-visitor-{uuid.uuid4().hex[:8]}",
            },
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions "
                    "(tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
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
                "INSERT INTO member_roles "
                "(tenant_id,id,created_at,updated_at,version,membership_id,role_id) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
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
def staff_setup(client, db_engine, make_tenant, make_user, make_membership):
    tenant = make_tenant()
    user = make_user(password_hash=sec.hash_password("qa-f0701b-pass-123"))
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name="qa-visitor-agent",
        display_name="qa-visitor-agent",
        status="active",
    )
    _seed_role(
        db_engine, tenant["id"], member["id"],
        (
            "visitor_conversations.read",
            "visitor_conversations.write",
            "visitor_conversations.assign",
        ),
    )

    def switch():
        client.cookies.clear()
        response = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": tenant["code"],
                "username": "qa-visitor-agent",
                "password": "qa-f0701b-pass-123",
            },
            headers=ORIGIN,
        )
        assert response.status_code == 200, response.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return {"member_id": member["id"], "csrf": csrf}

    return {"tenant": tenant, "member_id": member["id"], "switch": switch}


@pytest.fixture()
def public_site(staff_setup, monkeypatch):
    tenant = staff_setup["tenant"]
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ENABLED", "true")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_TENANT_ID", tenant["id"])
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_SITE_SLUG", SITE)
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ISSUE_PER_MINUTE_PER_IP", "100")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ISSUE_PER_MINUTE_PER_SITE", "500")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_MESSAGE_PER_MINUTE", "200")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_READ_PER_MINUTE", "200")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_RESUME_PER_MINUTE", "200")
    return staff_setup


def _issue(client):
    return client.post(
        "/public/visitor-sessions",
        json={
            "site_slug": SITE,
            "tab_id": str(uuid.uuid4()),
            "privacy_version": "v1",
        },
        headers=ORIGIN,
    )


def _bearer(token):
    return {**ORIGIN, "Authorization": f"Bearer {token}"}


def _inquiry(client, token, text="访客首条咨询", key=None):
    return client.post(
        "/public/inquiries",
        json={"client_message_id": str(key or uuid.uuid4()), "text": text},
        headers=_bearer(token),
    )


def _post(client, token, conversation_id, text="访客回复", key=None):
    return client.post(
        f"/public/conversations/{conversation_id}/messages",
        json={"client_message_id": str(key or uuid.uuid4()), "text": text},
        headers=_bearer(token),
    )


def _timeline(client, token, conversation_id, after_seq=0):
    return client.get(
        f"/public/conversations/{conversation_id}/messages?after_seq={after_seq}",
        headers=_bearer(token),
    )


def _read(client, token, conversation_id, through_seq):
    return client.post(
        f"/public/conversations/{conversation_id}/read",
        json={"through_seq": through_seq},
        headers=_bearer(token),
    )


def _count(model) -> int:
    with db.session() as session:
        return session.execute(select(func.count()).select_from(model)).scalar_one()


def test_01_issue_session_stores_sha256_and_86400_ttl(client, db_engine, public_site):
    response = _issue(client)
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    token = data["token"]
    assert data["token_type"] == "Bearer"
    assert len(token) == 43

    with db.session() as session:
        tab = session.execute(select(VisitorTab)).scalars().one()
        visitor = session.execute(select(VisitorSession)).scalars().one()
        assert visitor.id == tab.visitor_session_id
        assert tab.token_hash == hashlib.sha256(token.encode()).hexdigest()
        assert len(tab.token_hash) == 64
        assert token not in tab.token_hash
        ttl = (visitor.expires_at - datetime.now(UTC).replace(tzinfo=None)).total_seconds()
    assert 86390 <= ttl <= 86410, ttl
    print(
        f"PROBE step1 status=201 token_len=43 hash_len=64 ttl={ttl:.0f}s",
        flush=True,
    )


def test_02_inquiry_open_and_message_sender_version_seq(client, db_engine, public_site):
    token = _issue(client).json()["data"]["token"]
    inquiry = _inquiry(client, token)
    assert inquiry.status_code == 201, inquiry.text
    conversation = inquiry.json()["data"]["conversation"]
    conversation_id = conversation["id"]
    assert conversation["status"] == "open"
    assert conversation["last_message_seq"] == 1

    with db.session() as session:
        visitor = session.execute(select(VisitorSession)).scalars().one()
        before = session.get(VisitorConversation, (visitor.tenant_id, conversation_id))
        before_version, before_seq = before.version, before.last_message_seq

    sent = _post(client, token, conversation_id, text="第二条")
    assert sent.status_code in (200, 201), sent.text
    assert sent.json()["data"]["seq"] == 2

    with db.session() as session:
        visitor = session.execute(select(VisitorSession)).scalars().one()
        row = session.get(VisitorConversation, (visitor.tenant_id, conversation_id))
        message = session.execute(
            select(VisitorMessage).where(VisitorMessage.seq == 2)
        ).scalars().one()
        assert message.sender_type == "visitor"
        assert message.sender_id == visitor.id
        assert message.conversation_id == conversation_id
        after_version, after_seq = row.version, row.last_message_seq
    assert after_version == before_version + 1
    assert after_seq == before_seq + 1
    print(
        f"PROBE step2-3 inquiry=201 status=open send={sent.status_code} "
        f"sender=visitor_session version={before_version}->{after_version} "
        f"seq={before_seq}->{after_seq}",
        flush=True,
    )


def test_03_timeline_scope_and_read_cursor_monotonic(client, db_engine, public_site):
    token_a = _issue(client).json()["data"]["token"]
    token_b = _issue(client).json()["data"]["token"]
    conversation_id = _inquiry(client, token_a).json()["data"]["conversation"]["id"]

    own = _timeline(client, token_a, conversation_id)
    assert own.status_code == 200
    assert [m["seq"] for m in own.json()["data"]["messages"]] == [1]
    cross_get = _timeline(client, token_b, conversation_id)
    cross_post = _post(client, token_b, conversation_id)
    cross_read = _read(client, token_b, conversation_id, 1)
    assert (cross_get.status_code, cross_post.status_code, cross_read.status_code) == (
        404,
        404,
        404,
    )

    second = _post(client, token_a, conversation_id, text="第二条")
    assert second.status_code in (200, 201), second.text
    first = _read(client, token_a, conversation_id, 2)
    assert first.status_code == 200
    assert first.json()["data"]["read_seq"] == 2
    over = _read(client, token_a, conversation_id, 3)
    assert over.status_code == 422
    # 契约口径：只增不减——回拨 200 且游标不变；越界才 422。
    rollback = _read(client, token_a, conversation_id, 1)
    assert rollback.status_code == 200, rollback.text
    assert rollback.json()["data"]["read_seq"] == 2
    with db.session() as session:
        cursor = session.execute(select(VisitorReadCursor)).scalars().one()
        assert cursor.read_seq == 2
    print(
        f"PROBE step4 own=200 cross={cross_get.status_code}/{cross_post.status_code}/"
        f"{cross_read.status_code} over=422 rollback={rollback.status_code} "
        f"read_seq={cursor.read_seq}",
        flush=True,
    )


def test_04_disabled_gate_404_and_zero_writes(client, db_engine, public_site, monkeypatch):
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_ENABLED", "false")
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_TENANT_ID", public_site["tenant"]["id"])
    monkeypatch.setenv("WEB_SUPPORT_PUBLIC_SITE_SLUG", SITE)
    models = (
        VisitorSession,
        VisitorTab,
        VisitorConversation,
        VisitorMessage,
        VisitorReadCursor,
    )
    before = {m.__tablename__: _count(m) for m in models}
    conv = str(uuid.uuid4())
    calls = [
        lambda: client.post(
            "/public/visitor-sessions",
            json={"site_slug": SITE, "tab_id": str(uuid.uuid4()), "privacy_version": "v1"},
            headers=ORIGIN,
        ),
        lambda: client.post(
            "/public/visitor-sessions/resume",
            headers=_bearer("dummy-token"),
        ),
        lambda: client.post(
            "/public/inquiries",
            json={"client_message_id": str(uuid.uuid4()), "text": "x"},
            headers=_bearer("dummy-token"),
        ),
        lambda: client.get(
            f"/public/conversations/{conv}/messages",
            headers=_bearer("dummy-token"),
        ),
        lambda: client.post(
            f"/public/conversations/{conv}/messages",
            json={"client_message_id": str(uuid.uuid4()), "text": "x"},
            headers=_bearer("dummy-token"),
        ),
        lambda: client.post(
            f"/public/conversations/{conv}/read",
            json={"through_seq": 1},
            headers=_bearer("dummy-token"),
        ),
    ]
    statuses = [call().status_code for call in calls]
    assert statuses == [404] * 6, statuses
    after = {m.__tablename__: _count(m) for m in models}
    assert after == before, (before, after)
    print(f"PROBE step5 disabled_statuses={statuses} writes=0", flush=True)


def test_05_staff_sees_inquiry_and_claims(client, db_engine, public_site):
    token = _issue(client).json()["data"]["token"]
    conversation_id = _inquiry(client, token).json()["data"]["conversation"]["id"]

    actor = public_site["switch"]()
    listed = client.get(
        "/api/v1/visitor-conversations?status=open&limit=100",
        headers=ORIGIN,
    )
    assert listed.status_code == 200, listed.text
    ids = {row["id"] for row in listed.json()["data"]}
    assert conversation_id in ids

    with db.session() as session:
        visitor = session.execute(select(VisitorSession)).scalars().one()
        row = session.get(VisitorConversation, (visitor.tenant_id, conversation_id))
        version = row.version

    claim = client.post(
        f"/api/v1/visitor-conversations/{conversation_id}/claim",
        headers={
            **ORIGIN,
            "X-CSRF-Token": actor["csrf"],
            "If-Match": f'"{version}"',
        },
    )
    assert claim.status_code == 200, claim.text
    assert claim.json()["data"]["status"] == "assigned"
    assert claim.json()["data"]["assignee_id"] == actor["member_id"]
    print(
        f"PROBE step6 listed=200 claim=200 status=assigned assignee={actor['member_id']}",
        flush=True,
    )


def test_06_no_legacy_side_effects_or_provider_calls(
    client, db_engine, public_site
):
    legacy = (Message, Conversation, Contact, QuotaBucket)
    before = {model.__tablename__: _count(model) for model in legacy}

    provider_calls = []

    def _forbidden_provider(settings):
        provider_calls.append(settings)
        raise AssertionError("访客站内消息不得调用 provider")

    client.app.state.provider_adapter_factory = _forbidden_provider

    token = _issue(client).json()["data"]["token"]
    conversation_id = _inquiry(client, token).json()["data"]["conversation"]["id"]
    _post(client, token, conversation_id, text="站内回复")
    _read(client, token, conversation_id, 1)

    after = {model.__tablename__: _count(model) for model in legacy}
    assert after == before, (before, after)
    assert provider_calls == []
    print(
        f"PROBE step7 legacy_before={before} legacy_after={after} provider_calls=0",
        flush=True,
    )


def test_07_concurrent_same_client_message_id_single_row(
    client, db_engine, public_site
):
    token = _issue(client).json()["data"]["token"]
    conversation_id = _inquiry(client, token).json()["data"]["conversation"]["id"]
    key = str(uuid.uuid4())
    barrier = threading.Barrier(2)

    def send():
        barrier.wait(timeout=10)
        return _post(client, token, conversation_id, text="并发同 key", key=key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = [f.result(timeout=30) for f in [pool.submit(send), pool.submit(send)]]
    statuses = sorted(r.status_code for r in responses)
    assert statuses == [200, 201], statuses
    with db.session() as session:
        count = session.execute(
            select(func.count())
            .select_from(VisitorMessage)
            .where(VisitorMessage.conversation_id == conversation_id)
        ).scalar_one()
    assert count == 2  # 首条咨询 + 1 条并发消息
    print(f"PROBE concurrent statuses={statuses} rows={count}", flush=True)
