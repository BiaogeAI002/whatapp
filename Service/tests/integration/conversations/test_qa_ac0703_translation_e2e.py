"""AC07.03 翻译端到端独立验收（测试QA2，真实 HTTP + 真实 MySQL）。

覆盖：创建→执行→确认不外发；provider 超时/错误降级且原文不丢；自然键并发幂等；
跨租户/无权限；GET 视图与 cache-control。不 import 既有 F07.03 用例。
"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.conversations.models import Message
from app.modules.identity.models import JobRun
from app.modules.translations import service as translation_service
from app.modules.translations.models import TranslationJob
from app.modules.translations.provider import MockTranslationProvider
from app.workers.translation_worker import run_once

ORIGIN = {"Origin": "http://testserver"}
QA_PERMS = (
    "translations.read",
    "translations.write",
    "messages.read",
    "conversations.create",
    "conversations.update",
)


def _headers(csrf: str, *, key: str | None = None) -> dict:
    result = {**ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        result["Idempotency-Key"] = key
    return result


@pytest.fixture()
def qa_setup(client, login_in_tenant, make_tenant, make_conversation_assets, add_messages):
    tenant = make_tenant()
    actor = login_in_tenant(tenant, codes=QA_PERMS)
    assets = make_conversation_assets(tenant["id"])
    conversation = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": assets["connection_id"],
            "contact_id": assets["contact_id"],
        },
        headers=_headers(actor["csrf"], key=f"qa-ac0703-conv-{uuid.uuid4().hex[:8]}"),
    ).json()["data"]
    message = add_messages(
        tenant_id=tenant["id"],
        conversation_id=conversation["id"],
        connection_id=assets["connection_id"],
        rows=[(1, "inbound", "客户原文 hello")],
    )[0]
    return {
        "tenant": tenant,
        "member_id": actor["member_id"],
        "csrf": actor["csrf"],
        "connection_id": assets["connection_id"],
        "conversation_id": conversation["id"],
        "message_id": message["id"],
    }


def _create(client, setup, *, locale: str = "en", channel: str = "whatsapp") -> dict:
    response = client.post(
        f"/api/v1/messages/{setup['message_id']}/translations",
        json={"source_channel": channel, "target_locale": locale},
        headers=_headers(setup["csrf"]),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def _get(client, job_id: str) -> dict:
    response = client.get(f"/api/v1/translations/{job_id}", headers=ORIGIN)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _confirm(client, setup, job_id: str):
    return client.post(
        f"/api/v1/translations/{job_id}/confirm",
        headers=_headers(setup["csrf"]),
    )


def _message_json(client, setup) -> dict:
    response = client.get(f"/api/v1/messages/{setup['message_id']}", headers=ORIGIN)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _message_count(db_engine, setup) -> int:
    with Session(db_engine) as session:
        return session.execute(
            select(func.count())
            .select_from(Message)
            .where(Message.tenant_id == setup["tenant"]["id"])
        ).scalar_one()


def _count_translation_rows(db_engine, setup) -> int:
    with Session(db_engine) as session:
        return session.execute(
            select(func.count())
            .select_from(TranslationJob)
            .where(TranslationJob.tenant_id == setup["tenant"]["id"])
        ).scalar_one()


def _count_translation_runs(db_engine, setup) -> int:
    with Session(db_engine) as session:
        return session.execute(
            select(func.count())
            .select_from(JobRun)
            .where(
                JobRun.tenant_id == setup["tenant"]["id"],
                JobRun.kind == "translation",
            )
        ).scalar_one()


def _count_translate_calls(monkeypatch) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []
    original = MockTranslationProvider.translate

    def counting(self, text: str, target_locale: str) -> str:
        calls.append((text, target_locale))
        return original(self, text, target_locale)

    monkeypatch.setattr(MockTranslationProvider, "translate", counting)
    return calls


def test_success_then_confirm_never_sends_and_keeps_message(
    client, qa_setup, db_engine, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_MOCK_MODE", "ok")
    setup = qa_setup
    before_view = _message_json(client, setup)
    before_count = _message_count(db_engine, setup)
    calls = _count_translate_calls(monkeypatch)

    created = _create(client, setup)
    assert created["status"] == "pending"
    assert created["confirmed_at"] is None
    assert created["source_channel"] == "whatsapp"
    assert created["message_id"] == setup["message_id"]

    assert run_once() is True
    fetched = _get(client, created["job_id"])
    assert fetched["status"] == "succeeded"
    assert fetched["translated_text"] == "[en] 客户原文 hello"
    assert fetched["confirmed_at"] is None
    assert fetched["provider"] == "mock"

    confirmed = _confirm(client, setup, created["job_id"])
    assert confirmed.status_code == 200, confirmed.text
    data = confirmed.json()["data"]
    assert data["status"] == "succeeded"
    assert data["confirmed_at"] is not None
    assert data["version"] == fetched["version"] + 1
    # 已确认幂等：再次 confirm 返回同一确认时间且不 +version。
    again = _confirm(client, setup, created["job_id"])
    assert again.status_code == 200
    assert again.json()["data"]["confirmed_at"] == data["confirmed_at"]
    assert again.json()["data"]["version"] == data["version"]

    # 不自动外发：消息条数不变、没有新增 outbound；原文与 MessageView 不变。
    assert _message_count(db_engine, setup) == before_count
    assert _message_json(client, setup) == before_view
    assert before_view["direction"] == "inbound"
    # provider 只被翻译通道调用一次，且不读/回写消息正文。
    assert calls == [("客户原文 hello", "en")]

    print(
        "PROBE success_confirm status=succeeded confirmed=True "
        f"provider_calls={len(calls)} translated='{fetched['translated_text']}' "
        f"messages_before_after={before_count}->{_message_count(db_engine, setup)} "
        "message_view_unchanged=True"
    )


def test_provider_error_marks_failed_and_keeps_original(
    client, qa_setup, db_engine, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_MOCK_MODE", "error")
    setup = qa_setup
    before_view = _message_json(client, setup)

    created = _create(client, setup)
    assert translation_service.process_translation(setup["tenant"]["id"], created["job_id"]) is True

    failed = _get(client, created["job_id"])
    assert failed["status"] == "failed"
    assert failed["error_code"] == "TRANSLATION_PROVIDER_ERROR"
    assert failed["translated_text"] is None
    assert failed["confirmed_at"] is None
    # 失败不可确认。
    denied = _confirm(client, setup, created["job_id"])
    assert denied.status_code == 409, denied.text
    assert denied.json()["error"]["code"] == "STATE_CONFLICT"
    # 原文不丢，MessageView 不变。
    assert _message_json(client, setup) == before_view
    assert before_view["body"] == "客户原文 hello"

    print(
        "PROBE provider_error status=failed code=TRANSLATION_PROVIDER_ERROR "
        "translated_text=None confirm_http=409 message_view_unchanged=True"
    )


def test_provider_timeout_marks_failed_and_keeps_original(
    client, qa_setup, db_engine, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_MOCK_MODE", "timeout")
    setup = qa_setup
    before_view = _message_json(client, setup)

    created = _create(client, setup)
    assert translation_service.process_translation(setup["tenant"]["id"], created["job_id"]) is True

    failed = _get(client, created["job_id"])
    assert failed["status"] == "failed"
    assert failed["error_code"] == "TRANSLATION_TIMEOUT"
    assert failed["translated_text"] is None
    assert _message_json(client, setup) == before_view
    # 失败 Job 的 JobRun 也是 failed，不标 success。
    with Session(db_engine) as session:
        run = session.get(JobRun, (setup["tenant"]["id"], created["job_id"]))
        assert run is not None and run.status == "failed"

    print(
        "PROBE provider_timeout status=failed code=TRANSLATION_TIMEOUT "
        "translated_text=None jobrun=failed message_view_unchanged=True"
    )


def test_concurrent_same_natural_key_creates_one_job_and_calls_provider_once(
    client, qa_setup, db_engine, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_MOCK_MODE", "ok")
    setup = qa_setup
    barrier = Barrier(2)

    def post_once():
        barrier.wait(timeout=5)
        return client.post(
            f"/api/v1/messages/{setup['message_id']}/translations",
            json={"source_channel": "whatsapp", "target_locale": "en"},
            headers=_headers(setup["csrf"]),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = [
            future.result(timeout=20)
            for future in [pool.submit(post_once), pool.submit(post_once)]
        ]

    assert [response.status_code for response in responses] == [202, 202], [
        response.text for response in responses
    ]
    job_ids = {response.json()["data"]["job_id"] for response in responses}
    assert len(job_ids) == 1
    assert _count_translation_rows(db_engine, setup) == 1
    assert _count_translation_runs(db_engine, setup) == 1

    calls = _count_translate_calls(monkeypatch)
    assert translation_service.process_translation(setup["tenant"]["id"], job_ids.pop()) is True
    assert calls == [("客户原文 hello", "en")]

    print(
        "PROBE concurrent_natural_key responses=202+202 job_ids=1 rows=1 runs=1 "
        "provider_calls=1"
    )


def test_cross_tenant_404_and_permission_403_and_confirm_scope(
    client, qa_setup, monkeypatch, login_in_tenant, make_tenant
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    setup = qa_setup
    created = _create(client, setup)
    job_id = created["job_id"]
    message_id = setup["message_id"]

    # 同租户只读成员（有 translations.read，无 write）。
    reader = login_in_tenant(setup["tenant"], codes=("translations.read", "messages.read"))
    assert client.get(f"/api/v1/translations/{job_id}", headers=ORIGIN).status_code == 200
    denied_create = client.post(
        f"/api/v1/messages/{message_id}/translations",
        json={"target_locale": "fr"},
        headers=_headers(reader["csrf"]),
    )
    assert denied_create.status_code == 403
    denied_confirm = client.post(
        f"/api/v1/translations/{job_id}/confirm",
        headers=_headers(reader["csrf"]),
    )
    assert denied_confirm.status_code == 403

    # 同租户无 translations.read 的成员。
    nobody = login_in_tenant(setup["tenant"], codes=("messages.read",))
    assert client.get(f"/api/v1/translations/{job_id}", headers=ORIGIN).status_code == 403
    assert client.post(
        f"/api/v1/translations/{job_id}/confirm",
        headers=_headers(nobody["csrf"]),
    ).status_code == 403

    # 跨租户：读/建/确认全部 404，不泄露存在性。
    other = login_in_tenant(
        make_tenant(),
        codes=("translations.read", "translations.write", "messages.read"),
    )
    assert client.get(f"/api/v1/translations/{job_id}", headers=ORIGIN).status_code == 404
    other_create = client.post(
        f"/api/v1/messages/{message_id}/translations",
        json={"target_locale": "en"},
        headers=_headers(other["csrf"]),
    )
    assert other_create.status_code == 404
    assert client.post(
        f"/api/v1/translations/{job_id}/confirm",
        headers=_headers(other["csrf"]),
    ).status_code == 404

    print(
        "PROBE isolation reader_create=403 reader_confirm=403 no_read_get=403 "
        "cross_get=404 cross_create=404 cross_confirm=404"
    )


def test_view_shape_cache_control_and_source_channel_validation(
    client, qa_setup, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    setup = qa_setup
    created = _create(client, setup)
    fetched = client.get(f"/api/v1/translations/{created['job_id']}", headers=ORIGIN)
    assert fetched.status_code == 200
    assert fetched.headers["Cache-Control"] == "private, no-store"
    data = fetched.json()["data"]
    assert set(data) == {
        "job_id",
        "message_id",
        "source_channel",
        "target_locale",
        "translated_text",
        "provider",
        "status",
        "error_code",
        "confirmed_at",
        "created_at",
        "version",
    }
    assert "source_text" not in data

    bad_channel = client.post(
        f"/api/v1/messages/{setup['message_id']}/translations",
        json={"source_channel": "web_support", "target_locale": "en"},
        headers=_headers(setup["csrf"]),
    )
    assert bad_channel.status_code == 422

    print(
        "PROBE view_keys=11 source_text=False cache='private, no-store' "
        "web_support_http=422"
    )
