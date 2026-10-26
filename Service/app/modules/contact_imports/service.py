"""F10.01A tenant-scoped manual import creation and versioned reads."""

import base64
import binascii
import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.core.config import Settings
from app.core.errors import (
    INVALID_REQUEST,
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
)
from app.modules.contact_imports import schemas as sch
from app.modules.contact_imports.models import ContactImport, ContactImportRow
from app.modules.contact_imports.secrets import (
    ImportSecretError,
    decrypt_import_phone,
    encrypt_import_phone,
)
from app.modules.contacts.service import normalize_phone
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity.models import JobRun
from app.modules.identity.services import jobs as job_svc
from app.modules.identity.services.common import ServiceError, iso, now

_NOT_FOUND = "联系人导入不存在"
_IDEMPOTENCY_CONFLICT = "Idempotency-Key 已用于不同请求"
_INVALID_CURSOR = "cursor 无效或已失效"
_PARSER_VERSION = "manual-v1"
_CURSOR_VERSION = 1


def _mask(phone: str | None) -> str | None:
    if not phone or len(phone) < 4:
        return phone
    return f"{phone[:3]}****{phone[-4:]}"


def _phone_context(tenant_id: str, import_id: str, row_id: str) -> str:
    return f"{tenant_id}:{import_id}:{row_id}"


def _canonical_source_hash(body: sch.CreateManualImportRequest) -> str:
    payload = {
        "parser_version": _PARSER_VERSION,
        "default_region": body.default_region,
        "rows": [
            {
                "phone": row.phone,
                "display_name": row.display_name,
                "variables": dict(sorted(row.variables.items())),
            }
            for row in body.rows
        ],
    }
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _config_hash(
    *,
    default_region: str | None,
    selected_row_ids: list[str],
) -> str:
    payload = json.dumps(
        {
            "parser_version": _PARSER_VERSION,
            "default_region": default_region,
            "selected_row_ids": sorted(selected_row_ids),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _request_hash(body: sch.CreateManualImportRequest) -> str:
    return _canonical_source_hash(body)


def _import_view(row: ContactImport) -> dict[str, Any]:
    return {
        "id": row.id,
        "source_kind": row.source_kind,
        "status": row.status,
        "counts": row.counts,
        "default_region": row.default_region,
        "source_hash": row.source_hash,
        "config_hash": row.config_hash,
        "validation_job_id": row.validation_job_id,
        "processing_job_id": row.processing_job_id,
        "confirmed_by": row.confirmed_by,
        "created_at": iso(row.created_at),
        "version": row.version,
    }


def _idempotency_record(
    session: Session,
    tenant_id: str,
    member_id: str,
    key: str,
    *,
    request_hash: str,
    current: bool = False,
) -> IdempotencyRecord | None:
    lookup = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == member_id,
        IdempotencyRecord.operation == "contact_import.create",
        IdempotencyRecord.key == key,
    )
    row = (
        session.execute(lookup.with_for_update()).scalar_one_or_none()
        if current
        else session.execute(lookup).scalar_one_or_none()
    )
    if row is not None and not current:
        row = session.execute(lookup.with_for_update()).scalar_one_or_none()
    if row is None:
        return None
    if row.expires_at <= now():
        session.delete(row)
        session.flush()
        return None
    if row.request_hash != request_hash:
        raise ServiceError(STATE_CONFLICT, _IDEMPOTENCY_CONFLICT, status_code=409)
    return row


def _existing_result(
    session: Session,
    tenant_id: str,
    record: IdempotencyRecord,
) -> dict[str, Any]:
    row = session.get(ContactImport, (tenant_id, record.resource_id))
    if row is None or row.validation_job_id is None:
        raise ServiceError(STATE_CONFLICT, "幂等结果已失效", status_code=409)
    return job_svc.get_job(tenant_id, row.validation_job_id)


def create_manual_import(
    tenant_id: str,
    member_id: str,
    body: sch.CreateManualImportRequest,
    *,
    idempotency_key: str,
    settings: Settings | None = None,
) -> tuple[dict[str, Any], bool]:
    resolved_settings = settings or Settings()
    source_hash = _canonical_source_hash(body)
    request_hash = _request_hash(body)
    with db.session() as session:
        existing = _idempotency_record(
            session,
            tenant_id,
            member_id,
            idempotency_key,
            request_hash=request_hash,
        )
        if existing is not None:
            return _existing_result(session, tenant_id, existing), False

        timestamp = now()
        import_id = str(uuid.uuid4())
        normalized_rows: list[ContactImportRow] = []
        error_count = 0
        selected_ids: list[str] = []
        for row_number, item in enumerate(body.rows, start=1):
            row_id = str(uuid.uuid4())
            display_name = item.display_name or None
            try:
                normalized = normalize_phone(item.phone, body.default_region)
            except ServiceError:
                error_count += 1
                normalized_rows.append(
                    ContactImportRow(
                        tenant_id=tenant_id,
                        id=row_id,
                        import_id=import_id,
                        row_number=row_number,
                        normalized_contact_ref=None,
                        phone_ciphertext=None,
                        display_name=display_name,
                        variables=item.variables,
                        disposition="error",
                        selected=False,
                        error_codes=["PHONE_INVALID"],
                        created_at=timestamp,
                        updated_at=timestamp,
                        version=1,
                    )
                )
                continue
            selected_ids.append(row_id)
            normalized_rows.append(
                ContactImportRow(
                    tenant_id=tenant_id,
                    id=row_id,
                    import_id=import_id,
                    row_number=row_number,
                    normalized_contact_ref=hashlib.sha256(
                        f"{tenant_id}:{normalized}".encode()
                    ).hexdigest(),
                    phone_ciphertext=encrypt_import_phone(
                        normalized,
                        context=_phone_context(tenant_id, import_id, row_id),
                        settings=resolved_settings,
                    ),
                    display_name=display_name,
                    variables=item.variables,
                    disposition="valid",
                    selected=True,
                    error_codes=[],
                    created_at=timestamp,
                    updated_at=timestamp,
                    version=1,
                )
            )

        counts = {
            "total": len(body.rows),
            "valid": len(body.rows) - error_count,
            "error": error_count,
            "duplicate": 0,
            "conflict": 0,
        }
        row = ContactImport(
            tenant_id=tenant_id,
            id=import_id,
            source_kind="manual",
            source_hash=source_hash,
            config_hash=_config_hash(
                default_region=body.default_region,
                selected_row_ids=selected_ids,
            ),
            default_region=body.default_region,
            status="validating",
            counts=counts,
            initiator_member_id=member_id,
            created_at=timestamp,
            updated_at=timestamp,
            version=1,
        )
        session.add(row)
        session.add_all(normalized_rows)
        session.flush()

        job = JobRun(
            tenant_id=tenant_id,
            kind="contact_import_validate",
            resource_type="contact_import",
            resource_id=import_id,
            initiator_type="member",
            initiator_id=member_id,
            expected_resource_version=1,
            status="pending",
            processed=0,
            succeeded=0,
            failed=0,
            attempt=0,
            created_at=timestamp,
            updated_at=timestamp,
            version=1,
        )
        session.add(job)
        session.flush()
        row.validation_job_id = job.id
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation="contact_import.create",
                key=idempotency_key,
                request_hash=request_hash,
                resource_id=import_id,
                http_status=202,
                expires_at=timestamp + timedelta(hours=24),
                created_at=timestamp,
                updated_at=timestamp,
                version=1,
            )
        )
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            existing = _idempotency_record(
                session,
                tenant_id,
                member_id,
                idempotency_key,
                request_hash=request_hash,
                current=True,
            )
            if existing is not None:
                return _existing_result(session, tenant_id, existing), False
            raise ServiceError(
                STATE_CONFLICT,
                "联系人导入创建冲突",
                status_code=409,
            ) from exc
        return job_svc.get_job(tenant_id, job.id), True


def get_import(tenant_id: str, import_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(ContactImport).where(
                ContactImport.tenant_id == tenant_id,
                ContactImport.id == import_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        return _import_view(row)


def _fingerprint(tenant_id: str, import_id: str, disposition: str | None) -> str:
    payload = json.dumps(
        {
            "tenant_id": tenant_id,
            "import_id": import_id,
            "disposition": disposition,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _encode_cursor(row_number: int, row_id: str, fingerprint: str) -> str:
    payload = json.dumps(
        {
            "v": _CURSOR_VERSION,
            "row_number": row_number,
            "row_id": row_id,
            "filters": fingerprint,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[int, str, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
        if payload.get("v") != _CURSOR_VERSION:
            raise ValueError
        return (
            int(payload["row_number"]),
            str(uuid.UUID(payload["row_id"])),
            str(payload["filters"]),
        )
    except (
        KeyError,
        TypeError,
        ValueError,
        binascii.Error,
        json.JSONDecodeError,
    ) as exc:
        raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400) from exc


def _row_view(
    row: ContactImportRow,
    *,
    full_phone: bool,
    settings: Settings,
) -> dict[str, Any]:
    phone: str | None = None
    if row.phone_ciphertext is not None:
        try:
            phone = decrypt_import_phone(
                row.phone_ciphertext,
                context=_phone_context(row.tenant_id, row.import_id, row.id),
                settings=settings,
            )
        except ImportSecretError as exc:
            raise ServiceError(
                STATE_CONFLICT,
                "联系人导入号码快照不可读取",
                status_code=409,
            ) from exc
    return {
        "id": row.id,
        "row_number": row.row_number,
        "phone": phone if full_phone else _mask(phone),
        "phone_masked": _mask(phone),
        "display_name": row.display_name,
        "variables": row.variables,
        "disposition": row.disposition,
        "selected": row.selected,
        "error_codes": row.error_codes,
        "contact_id": row.contact_id,
    }


def list_import_rows(
    tenant_id: str,
    import_id: str,
    *,
    disposition: str | None,
    full_phone: bool,
    limit: int,
    cursor: str | None,
    settings: Settings | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    resolved_settings = settings or Settings()
    fingerprint = _fingerprint(tenant_id, import_id, disposition)
    conditions = [
        ContactImportRow.tenant_id == tenant_id,
        ContactImportRow.import_id == import_id,
    ]
    if disposition is not None:
        conditions.append(ContactImportRow.disposition == disposition)
    with db.session() as session:
        import_row = session.execute(
            select(ContactImport).where(
                ContactImport.tenant_id == tenant_id,
                ContactImport.id == import_id,
            )
        ).scalar_one_or_none()
        if import_row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        statement = select(ContactImportRow).where(*conditions)
        if cursor is not None:
            anchor_number, anchor_id, filters = _decode_cursor(cursor)
            if filters != fingerprint:
                raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400)
            anchor = session.execute(
                select(ContactImportRow.id).where(
                    ContactImportRow.tenant_id == tenant_id,
                    ContactImportRow.import_id == import_id,
                    ContactImportRow.row_number == anchor_number,
                    ContactImportRow.id == anchor_id,
                    *conditions,
                )
            ).scalar_one_or_none()
            if anchor is None:
                raise ServiceError(INVALID_REQUEST, _INVALID_CURSOR, status_code=400)
            statement = statement.where(
                or_(
                    ContactImportRow.row_number > anchor_number,
                    (
                        ContactImportRow.row_number == anchor_number
                    )
                    & (ContactImportRow.id > anchor_id),
                )
            )
        rows = list(
            session.execute(
                statement.order_by(
                    ContactImportRow.row_number,
                    ContactImportRow.id,
                ).limit(limit + 1)
            )
            .scalars()
            .all()
        )
        page = rows[:limit]
        next_cursor = (
            _encode_cursor(page[-1].row_number, page[-1].id, fingerprint)
            if len(rows) > limit and page
            else None
        )
        return [
            _row_view(item, full_phone=full_phone, settings=resolved_settings)
            for item in page
        ], next_cursor
