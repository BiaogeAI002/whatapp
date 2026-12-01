"""AC07.03 隐私擦除 × 翻译记录独立验收（测试QA2，真实 HTTP + 真实 MySQL）。

核心：messages 与 translation_jobs 之间没有级联，擦除必须先删翻译行，
否则删除消息会撞 ER 1451。本文件同时走 HTTP approve→worker 与直接数据库擦除两条路径。
"""

import uuid
from datetime import UTC, datetime

import pyotp
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import db
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import Conversation, Message
from app.modules.identity.models import JobRun
from app.modules.privacy.erase_data import preflight_contact_erase
from app.modules.privacy.erase_database import erase_contact_database
from app.modules.translations.models import TranslationJob
from app.workers.privacy_erase_worker import run_once
from tests.integration.privacy.conftest import PASSWORD

ORIGIN = {"Origin": "http://testserver"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _login(client, actor) -> str:
    client.cookies.clear()
    response = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": actor["tenant"]["code"],
            "username": actor["login_name"],
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    if response.status_code == 202:
        verified = client.post(
            "/api/v1/auth/mfa/verify",
            json={
                "challenge_id": response.json()["data"]["challenge_id"],
                "code": pyotp.TOTP(actor["secret"]).now(),
            },
            headers=ORIGIN,
        )
        assert verified.status_code == 200, verified.text
    else:
        assert response.status_code == 200, response.text
    return client.get("/api/v1/auth/csrf").json()["data"]["token"]


def _create_and_approve(client, setup) -> dict:
    requester_csrf = _login(client, setup["requester"])
    created = client.post(
        "/api/v1/privacy-requests",
        json={
            "subject_type": "contact",
            "subject_id": setup["contact_id"],
            "action": "erase",
            "reason": "synthetic QA AC07.03 erase with translations",
        },
        headers={
            **ORIGIN,
            "X-CSRF-Token": requester_csrf,
            "Idempotency-Key": f"qa-ac0703-privacy-{uuid.uuid4()}",
        },
    )
    assert created.status_code == 201, created.text
    request = created.json()["data"]
    approver_csrf = _login(client, setup["approver"])
    approved = client.post(
        f"/api/v1/privacy-requests/{request['id']}/approve",
        headers={**ORIGIN, "X-CSRF-Token": approver_csrf, "If-Match": '"1"'},
    )
    assert approved.status_code == 202, approved.text
    return approved.json()["data"]


def _seed_translated_messages(db_engine, setup) -> dict:
    """给 privacy 联系人建 1 会话 2 消息，各挂一条翻译（1 pending、1 succeeded 已确认）。"""

    tenant_id = setup["tenant"]["id"]
    contact_id = setup["contact_id"]
    member_id = setup["requester"]["member_id"]
    now = _now()
    seeded: dict = {
        "message_ids": [],
        "pending_job_id": None,
        "succeeded_job_id": None,
        "pending_run_id": None,
        "succeeded_run_id": None,
    }
    with db.session() as session:
        provider = ProviderConfig(
            tenant_id=tenant_id,
            provider="evolution",
            name=f"qa-ac0703-provider-{uuid.uuid4().hex[:8]}",
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        session.add(provider)
        session.flush()
        connection = BusinessConnection(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            provider="evolution",
            external_business_id=f"qa-ac0703-{uuid.uuid4().hex[:8]}",
            name="qa ac0703 connection",
            status="active",
            authorized_at=now,
            last_checked_at=now,
        )
        session.add(connection)
        session.flush()
        conversation = Conversation(
            tenant_id=tenant_id,
            connection_id=connection.id,
            contact_id=contact_id,
            external_chat_id="8613800138000@s.whatsapp.net",
            last_message_seq=2,
            archived=False,
            starred=False,
        )
        session.add(conversation)
        session.flush()
        for seq, status in ((1, "pending"), (2, "succeeded")):
            message = Message(
                tenant_id=tenant_id,
                conversation_id=conversation.id,
                connection_id=connection.id,
                seq=seq,
                direction="inbound",
                kind="text",
                body=f"erase translation body {seq}",
                external_message_id=f"wamid.qa-ac0703.{seq}",
                occurred_at=now,
            )
            session.add(message)
            session.flush()
            translation_id = str(uuid.uuid4())
            job_id = str(uuid.uuid4())
            run = JobRun(
                tenant_id=tenant_id,
                id=job_id,
                kind="translation",
                resource_type="translation",
                resource_id=translation_id,
                initiator_type="member",
                initiator_id=member_id,
                expected_resource_version=0,
                status="pending" if status == "pending" else "succeeded",
                attempt=0,
            )
            session.add(run)
            session.flush()
            session.add(
                TranslationJob(
                    tenant_id=tenant_id,
                    id=translation_id,
                    job_id=job_id,
                    message_id=message.id,
                    source_channel="whatsapp",
                    target_locale="en",
                    source_text=message.body,
                    translated_text=("[en] " + message.body) if status == "succeeded" else None,
                    provider="mock",
                    status=status,
                    requested_by=member_id,
                    confirmed_by=member_id if status == "succeeded" else None,
                    confirmed_at=now if status == "succeeded" else None,
                )
            )
            session.flush()
            seeded["message_ids"].append(message.id)
            if status == "pending":
                seeded["pending_job_id"] = job_id
                seeded["pending_run_id"] = job_id
            else:
                seeded["succeeded_job_id"] = job_id
                seeded["succeeded_run_id"] = job_id
        session.commit()
    return seeded


def _translation_count(db_engine, tenant_id: str) -> int:
    with Session(db_engine) as session:
        return session.execute(
            select(func.count())
            .select_from(TranslationJob)
            .where(TranslationJob.tenant_id == tenant_id)
        ).scalar_one()


def test_erase_database_deletes_translation_rows_before_messages(
    db_engine, privacy_setup
):
    setup = privacy_setup
    tenant_id = setup["tenant"]["id"]
    seeded = _seed_translated_messages(db_engine, setup)

    with db.session() as session:
        plan = preflight_contact_erase(session, tenant_id, setup["contact_id"])
        assert set(seeded["message_ids"]).issubset(set(plan.message_ids))
        counts = erase_contact_database(session, plan)
        session.commit()

    assert counts["translations"] == 2
    assert counts["translation_job_runs"] == 1
    assert counts["messages"] == 2
    assert _translation_count(db_engine, tenant_id) == 0
    with Session(db_engine) as session:
        for message_id in seeded["message_ids"]:
            assert session.get(Message, (tenant_id, message_id)) is None
        pending_run = session.get(JobRun, (tenant_id, seeded["pending_run_id"]))
        assert pending_run is not None
        assert pending_run.status == "failed"
        assert pending_run.error_code == "RESOURCE_ERASED"
        succeeded_run = session.get(JobRun, (tenant_id, seeded["succeeded_run_id"]))
        assert succeeded_run is not None and succeeded_run.status == "succeeded"

    print(
        "PROBE erase_direct counts_translations=2 counts_messages=2 "
        "pending_run=failed/RESOURCE_ERASED succeeded_run=succeeded no_1451=True"
    )


def test_erase_via_http_approve_worker_with_translation_rows(
    client, db_engine, privacy_setup, tmp_path
):
    setup = privacy_setup
    tenant_id = setup["tenant"]["id"]
    seeded = _seed_translated_messages(db_engine, setup)
    approved = _create_and_approve(client, setup)

    client.app.state.settings.files_private_dir = str(tmp_path / "private")
    assert run_once(settings=client.app.state.settings) is True

    status = client.get(
        f"/api/v1/privacy-requests/{approved['request']['id']}/erase",
        headers=ORIGIN,
    )
    assert status.status_code == 200, status.text
    data = status.json()["data"]
    assert data["status"] == "succeeded", data
    # counts 是擦除前 scope 计数（plan.counts，没有 translations 键）；翻译行是否
    # 被删以 DB 为准，见下一组断言。
    assert data["counts"]["messages"] == 2
    assert data["error_code"] is None
    assert _translation_count(db_engine, tenant_id) == 0
    with Session(db_engine) as session:
        pending_run = session.get(JobRun, (tenant_id, seeded["pending_run_id"]))
        assert pending_run is not None
        assert pending_run.status in ("succeeded", "failed")

    print(
        "PROBE erase_http status=succeeded scope_messages=2 "
        "translations_remaining=0 error_code=None no_1451=True"
    )

