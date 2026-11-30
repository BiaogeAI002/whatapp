"""F07.03（DEC07 mock-only）：翻译任务创建、执行、确认与租户隔离。

AC07.03 四条：
- 供应商超时/错误时翻译落 failed，原文仍可用；
- 成功后译文只到 succeeded 且 confirmed_at 为空，不自动外发；
- 未配置正规供应商时返回 409 TRANSLATION_PROVIDER_UNAVAILABLE（不是 500）；
- 日志不得出现供应商密钥配置值。
"""

import logging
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

ORIGIN = {"Origin": "http://testserver"}
TRANSLATION_PERMISSIONS = (
    "translations.read",
    "translations.write",
    "messages.read",
    "conversations.create",
    "conversations.update",
)


def headers(csrf: str, key: str | None = None) -> dict[str, str]:
    result = {**ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        result["Idempotency-Key"] = key
    return result


@pytest.fixture()
def translation_setup(
    client,
    login_in_tenant,
    make_tenant,
    make_conversation_assets,
    add_messages,
):
    tenant = make_tenant()
    actor = login_in_tenant(tenant, codes=TRANSLATION_PERMISSIONS)
    assets = make_conversation_assets(tenant["id"])
    conversation = client.post(
        "/api/v1/conversations",
        json={
            "connection_id": assets["connection_id"],
            "contact_id": assets["contact_id"],
        },
        headers=headers(actor["csrf"], f"f0703-conv-{uuid.uuid4().hex[:8]}"),
    ).json()["data"]
    message = add_messages(
        tenant_id=tenant["id"],
        conversation_id=conversation["id"],
        connection_id=assets["connection_id"],
        rows=[(1, "inbound", "客户原文 hello")],
    )[0]
    return {
        **actor,
        **assets,
        "tenant": tenant,
        "conversation_id": conversation["id"],
        "message_id": message["id"],
    }


def _create(client, setup, *, key: str | None = None) -> dict:
    response = client.post(
        f"/api/v1/messages/{setup['message_id']}/translations",
        json={"target_locale": "en"},
        headers=headers(setup["csrf"], key),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]


def _message_row(db_engine, setup) -> Message:
    with Session(db_engine) as session:
        row = session.get(
            Message,
            (setup["tenant"]["id"], setup["message_id"]),
        )
        assert row is not None
        return row


def _message_count(db_engine, setup) -> int:
    with Session(db_engine) as session:
        return session.execute(
            select(func.count())
            .select_from(Message)
            .where(Message.tenant_id == setup["tenant"]["id"])
        ).scalar_one()


def test_success_is_pending_confirmation_and_never_sends(
    client, translation_setup, db_engine, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_MOCK_MODE", "ok")
    setup = translation_setup
    before = _message_count(db_engine, setup)

    created = _create(client, setup, key=f"f0703-ok-{uuid.uuid4().hex[:8]}")
    assert created["status"] == "pending"
    assert created["confirmed_at"] is None

    assert translation_service.process_translation(
        setup["tenant"]["id"], created["job_id"]
    )

    fetched = client.get(f"/api/v1/translations/{created['job_id']}")
    assert fetched.status_code == 200, fetched.text
    data = fetched.json()["data"]
    assert data["status"] == "succeeded"
    assert data["translated_text"] == "[en] 客户原文 hello"
    assert data["confirmed_at"] is None

    confirmed = client.post(
        f"/api/v1/translations/{created['job_id']}/confirm",
        headers=headers(setup["csrf"], f"f0703-confirm-{uuid.uuid4().hex[:8]}"),
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["data"]["confirmed_at"] is not None

    # 原文快照未被覆盖，且整个翻译/确认链路没有新增外发消息。
    assert _message_row(db_engine, setup).body == "客户原文 hello"
    assert _message_count(db_engine, setup) == before


def test_duplicate_request_reuses_same_job(
    client, translation_setup, db_engine, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    setup = translation_setup
    first = _create(client, setup, key=f"f0703-idem-{uuid.uuid4().hex[:8]}")
    second = _create(client, setup, key=f"f0703-idem-{uuid.uuid4().hex[:8]}")
    assert first["job_id"] == second["job_id"]
    with Session(db_engine) as session:
        count = session.execute(
            select(func.count())
            .select_from(TranslationJob)
            .where(TranslationJob.tenant_id == setup["tenant"]["id"])
        ).scalar_one()
    assert count == 1


def test_provider_error_marks_failed_and_keeps_original(
    client, translation_setup, db_engine, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_MOCK_MODE", "error")
    setup = translation_setup

    created = _create(client, setup, key=f"f0703-err-{uuid.uuid4().hex[:8]}")
    assert translation_service.process_translation(
        setup["tenant"]["id"], created["job_id"]
    )

    data = client.get(f"/api/v1/translations/{created['job_id']}").json()["data"]
    assert data["status"] == "failed"
    assert data["error_code"] == "TRANSLATION_PROVIDER_ERROR"
    assert data["translated_text"] is None
    assert _message_row(db_engine, setup).body == "客户原文 hello"


def test_provider_timeout_marks_failed_and_keeps_original(
    client, translation_setup, db_engine, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_MOCK_MODE", "timeout")
    setup = translation_setup

    created = _create(client, setup, key=f"f0703-to-{uuid.uuid4().hex[:8]}")
    assert translation_service.process_translation(
        setup["tenant"]["id"], created["job_id"]
    )

    data = client.get(f"/api/v1/translations/{created['job_id']}").json()["data"]
    assert data["status"] == "failed"
    assert data["error_code"] == "TRANSLATION_TIMEOUT"
    assert _message_row(db_engine, setup).body == "客户原文 hello"


def test_unconfigured_provider_returns_409_not_500(
    client, translation_setup, monkeypatch
):
    monkeypatch.delenv("TRANSLATION_PROVIDER", raising=False)
    setup = translation_setup
    response = client.post(
        f"/api/v1/messages/{setup['message_id']}/translations",
        json={"target_locale": "en"},
        headers=headers(setup["csrf"], f"f0703-off-{uuid.uuid4().hex[:8]}"),
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "TRANSLATION_PROVIDER_UNAVAILABLE"


def test_provider_key_never_appears_in_logs(
    client, translation_setup, monkeypatch, caplog
):
    sentinel = "sk-f0703-should-never-be-logged"
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_API_KEY", sentinel)
    caplog.set_level(logging.INFO)
    setup = translation_setup

    created = _create(client, setup, key=f"f0703-log-{uuid.uuid4().hex[:8]}")
    translation_service.process_translation(
        setup["tenant"]["id"], created["job_id"]
    )

    assert sentinel not in caplog.text


def test_cross_tenant_job_is_404(
    client,
    translation_setup,
    login_in_tenant,
    make_tenant,
    monkeypatch,
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    setup = translation_setup
    created = _create(client, setup, key=f"f0703-x-{uuid.uuid4().hex[:8]}")

    other = login_in_tenant(make_tenant(), codes=("translations.read", "translations.write"))
    assert client.get(f"/api/v1/translations/{created['job_id']}").status_code == 404
    other_post = client.post(
        f"/api/v1/messages/{setup['message_id']}/translations",
        json={"target_locale": "en"},
        headers=headers(other["csrf"], f"f0703-x2-{uuid.uuid4().hex[:8]}"),
    )
    assert other_post.status_code == 404


def test_get_translation_cache_control_and_exact_view_keys(
    client, translation_setup, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    setup = translation_setup
    created = _create(client, setup)
    fetched = client.get(f"/api/v1/translations/{created['job_id']}")
    assert fetched.status_code == 200, fetched.text
    assert fetched.headers["Cache-Control"] == "private, no-store"
    assert set(fetched.json()["data"]) == {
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


def test_concurrent_same_natural_key_creates_one_job(
    client, translation_setup, db_engine, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_MOCK_MODE", "ok")
    setup = translation_setup
    barrier = Barrier(2)

    def post_once():
        barrier.wait(timeout=5)
        return client.post(
            f"/api/v1/messages/{setup['message_id']}/translations",
            json={"target_locale": "en"},
            headers=headers(setup["csrf"]),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = [
            future.result(timeout=15)
            for future in [pool.submit(post_once), pool.submit(post_once)]
        ]
    assert [r.status_code for r in responses] == [202, 202], [r.text for r in responses]
    job_ids = {r.json()["data"]["job_id"] for r in responses}
    assert len(job_ids) == 1
    with Session(db_engine) as session:
        assert session.execute(
            select(func.count())
            .select_from(TranslationJob)
            .where(TranslationJob.tenant_id == setup["tenant"]["id"])
        ).scalar_one() == 1
        assert session.execute(
            select(func.count())
            .select_from(JobRun)
            .where(
                JobRun.tenant_id == setup["tenant"]["id"],
                JobRun.kind == "translation",
            )
        ).scalar_one() == 1
    translate_calls: list[str] = []
    original = MockTranslationProvider.translate

    def counting_translate(self, text: str, target_locale: str) -> str:
        translate_calls.append(target_locale)
        return original(self, text, target_locale)

    monkeypatch.setattr(MockTranslationProvider, "translate", counting_translate)
    assert translation_service.process_translation(
        setup["tenant"]["id"], job_ids.pop()
    )
    assert translate_calls == ["en"]


def test_failed_translation_can_be_retried_with_new_job_id(
    client, translation_setup, db_engine, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_MOCK_MODE", "error")
    setup = translation_setup
    first = _create(client, setup)
    assert translation_service.process_translation(
        setup["tenant"]["id"], first["job_id"]
    )
    failed = client.get(f"/api/v1/translations/{first['job_id']}").json()["data"]
    assert failed["status"] == "failed"

    monkeypatch.setenv("TRANSLATION_MOCK_MODE", "ok")
    retried = _create(client, setup)
    assert retried["job_id"] != first["job_id"]
    assert retried["status"] == "pending"
    assert retried["error_code"] is None
    assert translation_service.process_translation(
        setup["tenant"]["id"], retried["job_id"]
    )
    assert client.get(
        f"/api/v1/translations/{retried['job_id']}"
    ).json()["data"]["status"] == "succeeded"
    with Session(db_engine) as session:
        assert session.execute(
            select(func.count())
            .select_from(TranslationJob)
            .where(TranslationJob.tenant_id == setup["tenant"]["id"])
        ).scalar_one() == 1


def test_concurrent_create_falls_back_after_integrity_error(
    client, translation_setup, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    setup = translation_setup
    first = _create(client, setup)
    calls: list[object] = []
    original = translation_service._find_existing

    def hide_once(*args, **kwargs):
        if not calls:
            calls.append(args)
            return None
        return original(*args, **kwargs)

    monkeypatch.setattr(translation_service, "_find_existing", hide_once)
    second = _create(client, setup)
    assert len(calls) == 1
    assert second["job_id"] == first["job_id"]


def test_eight_concurrent_requests_four_rounds_all_202(
    client, translation_setup, db_engine, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    setup = translation_setup
    for _round in range(4):
        barrier = Barrier(8)

        def post_once(_barrier=barrier):
            _barrier.wait(timeout=10)
            return client.post(
                f"/api/v1/messages/{setup['message_id']}/translations",
                json={"target_locale": "en"},
                headers=headers(setup["csrf"]),
            )

        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = [
                future.result(timeout=30)
                for future in [pool.submit(post_once) for _ in range(8)]
            ]
        statuses = [response.status_code for response in responses]
        print(f"round {_round + 1}: {statuses}")
        job_id = responses[0].json()["data"]["job_id"]
        assert statuses == [202] * 8, [
            (response.status_code, response.text) for response in responses
        ]
    with Session(db_engine) as session:
        assert session.execute(
            select(func.count())
            .select_from(TranslationJob)
            .where(TranslationJob.tenant_id == setup["tenant"]["id"])
        ).scalar_one() == 1
        assert session.execute(
            select(func.count())
            .select_from(JobRun)
            .where(
                JobRun.tenant_id == setup["tenant"]["id"],
                JobRun.kind == "translation",
            )
        ).scalar_one() == 1
    translate_calls: list[str] = []
    original = MockTranslationProvider.translate

    def counting_translate(self, text: str, target_locale: str) -> str:
        translate_calls.append(target_locale)
        return original(self, text, target_locale)

    monkeypatch.setattr(MockTranslationProvider, "translate", counting_translate)
    assert translation_service.process_translation(setup["tenant"]["id"], job_id)
    assert translate_calls == ["en"]


def test_two_threads_reopen_failed_row_once(
    client, translation_setup, db_engine, monkeypatch
):
    monkeypatch.setenv("TRANSLATION_PROVIDER", "mock")
    monkeypatch.setenv("TRANSLATION_MOCK_MODE", "error")
    setup = translation_setup
    failed = _create(client, setup)
    assert translation_service.process_translation(
        setup["tenant"]["id"], failed["job_id"]
    )
    assert client.get(
        f"/api/v1/translations/{failed['job_id']}"
    ).json()["data"]["status"] == "failed"

    monkeypatch.setenv("TRANSLATION_MOCK_MODE", "ok")
    # 放大竞态窗口：赢家持锁重开期间另一线程必须等锁。
    original_reopen = translation_service._reopen_failed

    def slow_reopen(*args, **kwargs):
        import time

        time.sleep(0.2)
        return original_reopen(*args, **kwargs)

    monkeypatch.setattr(translation_service, "_reopen_failed", slow_reopen)
    barrier = Barrier(2)

    def post_once(_barrier=barrier):
        _barrier.wait(timeout=10)
        return client.post(
            f"/api/v1/messages/{setup['message_id']}/translations",
            json={"target_locale": "en"},
            headers=headers(setup["csrf"]),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = [
            future.result(timeout=20)
            for future in [pool.submit(post_once), pool.submit(post_once)]
        ]
    assert [r.status_code for r in responses] == [202, 202], [
        r.text for r in responses
    ]
    job_ids = {r.json()["data"]["job_id"] for r in responses}
    assert len(job_ids) == 1
    with Session(db_engine) as session:
        runs = list(
            session.execute(
                select(JobRun).where(
                    JobRun.tenant_id == setup["tenant"]["id"],
                    JobRun.kind == "translation",
                )
            ).scalars()
        )
        assert len(runs) == 2  # 旧 failed + 唯一的新 pending
        pending = [run for run in runs if run.status == "pending"]
        assert len(pending) == 1
        assert pending[0].id == job_ids.pop()
