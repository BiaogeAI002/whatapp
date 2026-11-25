"""T04-C T4：媒体外发校验顺序与入队（幂等重放最前）。"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import Contact
from app.modules.conversations.models import QuotaReservation
from app.modules.files.models import FileRecord


def _headers(csrf: str, key: str = None):
    headers = {"Origin": "http://testserver", "X-CSRF-Token": csrf}
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _body(basis_id: str, file_id: str, *, caption=None, client_message_id=None):
    return {
        "client_message_id": client_message_id or str(uuid.uuid4()),
        "kind": "media",
        "file_id": file_id,
        "caption": caption,
        "purpose": "service",
        "business_basis": {"type": "inbound_reply", "id": basis_id},
    }


def _set_send_media(db_engine, setup, value: str) -> None:
    with Session(db_engine) as session:
        connection = session.get(
            BusinessConnection,
            (setup["tenant"]["id"], setup["connection_id"]),
        )
        provider = session.get(
            ProviderConfig,
            (setup["tenant"]["id"], connection.provider_config_id),
        )
        provider.capabilities = {**provider.capabilities, "send_media": value}
        session.commit()


def _add_file(
    db_engine,
    setup,
    *,
    purpose: str = "message_attachment",
    status: str = "ready",
    detected_mime: str = "image/png",
    size_bytes: int = 1024,
) -> str:
    file_id = str(uuid.uuid4())
    tenant_id = setup["tenant"]["id"]
    with Session(db_engine) as session:
        session.add(
            FileRecord(
                tenant_id=tenant_id,
                id=file_id,
                purpose=purpose,
                storage_key=f"tenants/{tenant_id}/quarantine/{file_id}",
                filename="photo.png",
                declared_mime=detected_mime,
                detected_mime=detected_mime,
                size_bytes=size_bytes,
                sha256="0" * 64 if status != "pending_upload" else None,
                status=status,
                upload_token_hash=None,
                upload_expires_at=(
                    datetime.now(UTC).replace(tzinfo=None)
                    if purpose == "contact_import"
                    else None
                ),
                uploaded_at=None,
                expires_at=None,
                scan_engine="test",
                scan_checked_at=None,
                error_code=None,
                created_by=setup["member_id"],
                created_at=datetime.now(UTC).replace(tzinfo=None),
                updated_at=datetime.now(UTC).replace(tzinfo=None),
                version=1,
            )
        )
        session.commit()
    return file_id


def _post(client, setup, body, *, key="t04c-media-send-123456"):
    return client.post(
        f"/api/v1/conversations/{setup['conversation']['id']}/messages",
        json=body,
        headers=_headers(setup["csrf"], key),
    )


def test_capability_unverified_wins_over_missing_file(client, outbound_ready, db_engine):
    # 默认 send_media 缺省 → unverified；file 不存在也必须先拿到能力 409。
    response = _post(
        client,
        outbound_ready,
        _body(outbound_ready["basis_id"], str(uuid.uuid4())),
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "PROVIDER_CAPABILITY_UNSUPPORTED"
    assert "未验证" in response.json()["error"]["message"]


def test_supported_capability_then_file_lookup(client, outbound_ready, db_engine):
    _set_send_media(db_engine, outbound_ready, "supported")
    missing = _post(
        client,
        outbound_ready,
        _body(outbound_ready["basis_id"], str(uuid.uuid4())),
    )
    assert missing.status_code == 404, missing.text
    assert missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_file_state_purpose_and_type_limits(client, outbound_ready, db_engine):
    _set_send_media(db_engine, outbound_ready, "supported")

    pending = _add_file(db_engine, outbound_ready, status="scanning")
    not_ready = _post(client, outbound_ready, _body(outbound_ready["basis_id"], pending))
    assert not_ready.status_code == 409, not_ready.text
    assert not_ready.json()["error"]["code"] == "MEDIA_FILE_NOT_READY"

    import_file = _add_file(db_engine, outbound_ready, purpose="contact_import")
    wrong_purpose = _post(
        client, outbound_ready, _body(outbound_ready["basis_id"], import_file)
    )
    assert wrong_purpose.status_code == 422, wrong_purpose.text
    assert wrong_purpose.json()["error"]["code"] == "VALIDATION_FAILED"

    csv_in_media = _add_file(
        db_engine, outbound_ready, detected_mime="text/csv"
    )
    bad_type = _post(
        client, outbound_ready, _body(outbound_ready["basis_id"], csv_in_media)
    )
    assert bad_type.status_code == 422, bad_type.text
    assert bad_type.json()["error"]["code"] == "MEDIA_TYPE_UNSUPPORTED"


def test_size_limit_rejects_over_upload_cap(client, outbound_ready, db_engine):
    _set_send_media(db_engine, outbound_ready, "supported")
    oversized = _add_file(
        db_engine, outbound_ready, size_bytes=11 * 1024 * 1024
    )
    response = _post(
        client, outbound_ready, _body(outbound_ready["basis_id"], oversized)
    )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "MEDIA_TOO_LARGE"


def test_media_row_and_reservation_then_replay_after_downgrade(
    client, outbound_ready, db_engine
):
    _set_send_media(db_engine, outbound_ready, "supported")
    file_id = _add_file(db_engine, outbound_ready)
    client_message_id = str(uuid.uuid4())
    first = _post(
        client,
        outbound_ready,
        _body(
            outbound_ready["basis_id"],
            file_id,
            caption="附图",
            client_message_id=client_message_id,
        ),
    )
    assert first.status_code == 202, first.text
    message = first.json()["data"]
    assert message["kind"] == "media"
    assert message["body"] is None
    assert message["caption"] == "附图"
    assert message["file_id"] == file_id
    assert message["attachment"] is None

    tenant_id = outbound_ready["tenant"]["id"]
    with Session(db_engine) as session:
        reservations = session.execute(
            select(func.count())
            .select_from(QuotaReservation)
            .where(QuotaReservation.tenant_id == tenant_id)
        ).scalar_one()
        assert reservations == 1

    # 能力回退后重放同一意图：返回原消息，不再 409，也不重复预留。
    _set_send_media(db_engine, outbound_ready, "unverified")
    replay = _post(
        client,
        outbound_ready,
        _body(
            outbound_ready["basis_id"],
            file_id,
            caption="附图",
            client_message_id=client_message_id,
        ),
    )
    assert replay.status_code in (200, 202), replay.text
    assert replay.json()["data"]["id"] == message["id"]
    with Session(db_engine) as session:
        reservations = session.execute(
            select(func.count())
            .select_from(QuotaReservation)
            .where(QuotaReservation.tenant_id == tenant_id)
        ).scalar_one()
        assert reservations == 1

    conflict = _post(
        client,
        outbound_ready,
        _body(
            outbound_ready["basis_id"],
            _add_file(db_engine, outbound_ready),
            client_message_id=client_message_id,
        ),
    )
    assert conflict.status_code == 409, conflict.text


def test_replay_wins_over_later_contact_block(client, outbound_ready, db_engine):
    """入队后联系人被 block：同一 client_message_id 重放必须返回原消息，不是 409。"""
    _set_send_media(db_engine, outbound_ready, "supported")
    file_id = _add_file(db_engine, outbound_ready)
    client_message_id = str(uuid.uuid4())
    body = _body(
        outbound_ready["basis_id"],
        file_id,
        client_message_id=client_message_id,
    )
    first = _post(client, outbound_ready, body)
    assert first.status_code == 202, first.text
    assert first.json()["data"]["id"]

    with Session(db_engine) as session:
        contact = session.get(
            Contact,
            (outbound_ready["tenant"]["id"], outbound_ready["contact_id"]),
        )
        contact.suppressed = True
        session.commit()

    replay = _post(client, outbound_ready, body)
    assert replay.status_code in (200, 202), replay.text
    assert replay.json()["data"]["id"] == first.json()["data"]["id"]
