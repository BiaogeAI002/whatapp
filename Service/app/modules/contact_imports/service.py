"""F10.01A tenant-scoped manual import creation and versioned reads."""

import base64
import binascii
import hashlib
import json
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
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
from app.modules.contact_imports.file_parser import (
    CSV_MIME,
    XLS_MIME,
    XLSX_MIME,
    ParsedImportRow,
    inspect_import_file,
    parse_import_file,
)
from app.modules.contact_imports.models import ContactImport, ContactImportRow
from app.modules.contact_imports.secrets import (
    ImportSecretError,
    decrypt_import_phone,
    encrypt_import_phone,
)
from app.modules.contacts.service import normalize_phone
from app.modules.conversations.models import Contact
from app.modules.developer.models import IdempotencyRecord
from app.modules.files.handoff import (
    ReadyContactImportFile,
    file_delete_in_progress,
    open_ready_contact_import_file,
)
from app.modules.files.models import FileRecord
from app.modules.identity.models import JobRun, Membership, Tenant
from app.modules.identity.repository import permissions
from app.modules.identity.services import job_cancel as job_cancel_svc
from app.modules.identity.services import jobs as job_svc
from app.modules.identity.services.common import ServiceError, iso, now

_NOT_FOUND = "联系人导入不存在"
_IDEMPOTENCY_CONFLICT = "Idempotency-Key 已用于不同请求"
_INVALID_CURSOR = "cursor 无效或已失效"
_PARSER_VERSIONS = {
    "manual": "manual-v1",
    "csv": "csv-v1",
    "xls": "xls-v1",
    "xlsx": "xlsx-v1",
}
_CURSOR_VERSION = 1


def _mask(phone: str | None) -> str | None:
    if not phone or len(phone) < 4:
        return phone
    return f"{phone[:3]}****{phone[-4:]}"


def _phone_context(tenant_id: str, import_id: str, row_id: str) -> str:
    return f"{tenant_id}:{import_id}:{row_id}"


def _canonical_source_hash(body: sch.CreateManualImportRequest) -> str:
    payload = {
        "parser_version": _PARSER_VERSIONS["manual"],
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
    parser_version: str,
    mapping_hash: str | None,
    default_region: str | None,
    selected_row_ids: list[str],
) -> str:
    config: dict[str, Any] = {
        "parser_version": parser_version,
        "default_region": default_region,
        "selected_row_ids": sorted(selected_row_ids),
    }
    if mapping_hash is not None:
        config["mapping_hash"] = mapping_hash
    payload = json.dumps(
        config,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _request_hash(body: sch.CreateManualImportRequest) -> str:
    return _canonical_source_hash(body)


def _mapping_payload(mapping: sch.ImportMapping | None) -> dict[str, Any] | None:
    if mapping is None:
        return None
    return mapping.model_dump(mode="json", exclude_none=True)


def _mapping_hash(mapping: sch.ImportMapping | None) -> str | None:
    payload = _mapping_payload(mapping)
    if payload is None:
        return None
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


def _file_request_hash(body: sch.CreateFileImportRequest) -> str:
    payload = body.model_dump(mode="json", exclude_none=True)
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


def _parser_version(source_kind: str) -> str:
    try:
        return _PARSER_VERSIONS[source_kind]
    except KeyError as exc:
        raise ValueError(f"unsupported contact import source: {source_kind}") from exc


def _file_source_kind(detected_mime: str) -> str:
    source_kind = {
        CSV_MIME: "csv",
        XLS_MIME: "xls",
        XLSX_MIME: "xlsx",
    }.get(detected_mime)
    if source_kind is None:
        raise ServiceError(
            "FILE_TYPE_NOT_ALLOWED",
            "联系人文件类型不受支持",
            status_code=422,
        )
    return source_kind


def _import_view(row: ContactImport) -> dict[str, Any]:
    mapping = (
        sch.ImportMapping.model_validate(row.mapping)
        if row.mapping is not None
        else None
    )
    return {
        "id": row.id,
        "source_kind": row.source_kind,
        "file_id": row.file_id,
        "mapping": mapping,
        "mapping_hash": _mapping_hash(mapping),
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
    operation: str,
    request_hash: str,
    current: bool = False,
) -> IdempotencyRecord | None:
    lookup = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_type == "member",
        IdempotencyRecord.actor_id == member_id,
        IdempotencyRecord.operation == operation,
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


def _manual_rows(
    body: sch.CreateManualImportRequest,
) -> list[ParsedImportRow]:
    return [
        ParsedImportRow(
            phone=row.phone,
            display_name=row.display_name,
            variables=row.variables,
            input_errors=[],
        )
        for row in body.rows
    ]


def _snapshot_rows(
    *,
    tenant_id: str,
    import_id: str,
    rows: list[ParsedImportRow],
    default_region: str | None,
    settings: Settings,
) -> tuple[list[ContactImportRow], dict[str, int], list[str]]:
    timestamp = now()
    normalized_rows: list[ContactImportRow] = []
    error_count = 0
    selected_ids: list[str] = []
    for row_number, item in enumerate(rows, start=1):
        row_id = str(uuid.uuid4())
        display_name = item.display_name or None
        if item.input_errors:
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
                    error_codes=item.input_errors,
                    created_at=timestamp,
                    updated_at=timestamp,
                    version=1,
                )
            )
            continue
        try:
            normalized = normalize_phone(item.phone, default_region)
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
                    settings=settings,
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
        "total": len(rows),
        "valid": len(rows) - error_count,
        "error": error_count,
        "duplicate": 0,
        "conflict": 0,
    }
    return normalized_rows, counts, selected_ids


def _persist_import(
    session: Session,
    *,
    tenant_id: str,
    member_id: str,
    rows: list[ParsedImportRow],
    source_kind: str,
    source_hash: str,
    file_id: str | None,
    source_file: ReadyContactImportFile | None = None,
    mapping: sch.ImportMapping | None,
    default_region: str | None,
    idempotency_key: str,
    operation: str,
    request_hash: str,
    settings: Settings | None = None,
) -> tuple[dict[str, Any], bool]:
    resolved_settings = settings or Settings()
    existing = _idempotency_record(
        session,
        tenant_id,
        member_id,
        idempotency_key,
        operation=operation,
        request_hash=request_hash,
    )
    if existing is not None:
        return _existing_result(session, tenant_id, existing), False

    if source_file is not None:
        # 解析与落库之间文件可能被删除或重扫；锁定同一 File 后按原始版本/hash/MIME 重验，
        # 并拒绝活动删除 Job，确保 Contact Import 引用与私有字节同生命周期。
        locked_file = session.execute(
            select(FileRecord)
            .where(
                FileRecord.tenant_id == tenant_id,
                FileRecord.id == source_file.file_id,
                FileRecord.purpose == "contact_import",
            )
            .with_for_update()
        ).scalar_one_or_none()
        if (
            locked_file is None
            or locked_file.status != "ready"
            or locked_file.version != source_file.version
            or locked_file.sha256 != source_file.sha256
            or locked_file.detected_mime != source_file.detected_mime
        ):
            raise ServiceError(
                "FILE_NOT_READY",
                "联系人文件在解析后状态已变化",
                status_code=409,
            )
        if file_delete_in_progress(session, tenant_id, locked_file.id):
            raise ServiceError(
                "FILE_DELETE_IN_PROGRESS",
                "文件正在删除，不能创建联系人导入",
                status_code=409,
            )
        file_id = locked_file.id

    timestamp = now()
    import_id = str(uuid.uuid4())
    normalized_rows, counts, selected_ids = _snapshot_rows(
        tenant_id=tenant_id,
        import_id=import_id,
        rows=rows,
        default_region=default_region,
        settings=resolved_settings,
    )
    row = ContactImport(
        tenant_id=tenant_id,
        id=import_id,
        source_kind=source_kind,
        file_id=file_id,
        mapping=_mapping_payload(mapping),
        source_hash=source_hash,
        config_hash=_config_hash(
            parser_version=_parser_version(source_kind),
            mapping_hash=_mapping_hash(mapping),
            default_region=default_region,
            selected_row_ids=selected_ids,
        ),
        default_region=default_region,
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
            operation=operation,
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
            operation=operation,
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


def create_manual_import(
    tenant_id: str,
    member_id: str,
    body: sch.CreateManualImportRequest,
    *,
    idempotency_key: str,
    settings: Settings | None = None,
) -> tuple[dict[str, Any], bool]:
    request_hash = _request_hash(body)
    with db.session() as session:
        return _persist_import(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            rows=_manual_rows(body),
            source_kind="manual",
            source_hash=_canonical_source_hash(body),
            file_id=None,
            mapping=None,
            default_region=body.default_region,
            idempotency_key=idempotency_key,
            operation="contact_import.create",
            request_hash=request_hash,
            settings=settings,
        )


def create_file_import(
    tenant_id: str,
    member_id: str,
    body: sch.CreateFileImportRequest,
    *,
    idempotency_key: str,
    settings: Settings,
) -> tuple[dict[str, Any], bool]:
    request_hash = _file_request_hash(body)
    operation = "contact_import.create.file"
    with db.session() as session:
        existing = _idempotency_record(
            session,
            tenant_id,
            member_id,
            idempotency_key,
            operation=operation,
            request_hash=request_hash,
        )
        if existing is not None:
            return _existing_result(session, tenant_id, existing), False

    with open_ready_contact_import_file(
        tenant_id,
        str(body.file_id),
        settings,
    ) as (file, stream):
        parsed = parse_import_file(stream, file.detected_mime, body.mapping)
        source_kind = _file_source_kind(file.detected_mime)

    with db.session() as session:
        return _persist_import(
            session,
            tenant_id=tenant_id,
            member_id=member_id,
            rows=parsed.rows,
            source_kind=source_kind,
            source_hash=file.sha256,
            file_id=file.file_id,
            source_file=file,
            mapping=body.mapping,
            default_region=body.default_region,
            idempotency_key=idempotency_key,
            operation=operation,
            request_hash=request_hash,
            settings=settings,
        )


def inspect_ready_file_columns(
    tenant_id: str,
    file_id: str,
    *,
    settings: Settings,
) -> dict[str, Any]:
    with open_ready_contact_import_file(tenant_id, file_id, settings) as (
        file,
        stream,
    ):
        columns, suggested_mapping = inspect_import_file(
            stream,
            file.detected_mime,
        )
    return {
        "file_id": file.file_id,
        "columns": columns,
        "suggested_mapping": suggested_mapping,
    }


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
        # 行游标必须携带版本和筛选指纹，不能把 JSON 数组或标量当成分页对象。
        if (
            not isinstance(payload, dict)
            or payload.get("v") != _CURSOR_VERSION
            or not isinstance(payload.get("row_id"), str)
            or not isinstance(payload.get("filters"), str)
        ):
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
        "normalized_contact_ref": row.normalized_contact_ref,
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


def list_import_error_export_rows(
    tenant_id: str,
    import_id: str,
    *,
    settings: Settings,
    limit: int = 1001,
) -> list[dict[str, Any]]:
    """Return the bounded masked row snapshots used by F10.01-C CSV generation."""

    with db.session() as session:
        rows = list(
            session.execute(
                select(ContactImportRow)
                .where(
                    ContactImportRow.tenant_id == tenant_id,
                    ContactImportRow.import_id == import_id,
                    ContactImportRow.disposition.in_(
                        ("error", "duplicate", "conflict")
                    ),
                )
                .order_by(ContactImportRow.row_number)
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [
            _row_view(row, full_phone=False, settings=settings)
            for row in rows
        ]


def _claim_next_job(kind: str) -> tuple[str, str, str, int] | None:
    while True:
        current = now()
        with db.session() as session:
            job = session.execute(
                select(JobRun)
                .where(
                    JobRun.kind == kind,
                    or_(
                        JobRun.status == "pending",
                        and_(
                            JobRun.status == "retrying",
                            or_(
                                JobRun.next_retry_at.is_(None),
                                JobRun.next_retry_at <= current,
                            ),
                        ),
                        and_(
                            JobRun.kind == kind,
                            JobRun.status == "running",
                            JobRun.lease_until.is_not(None),
                            JobRun.lease_until <= current,
                        ),
                    ),
                )
                .order_by(JobRun.created_at, JobRun.id)
                .with_for_update(skip_locked=True)
                .limit(1)
            ).scalar_one_or_none()
            if job is None:
                return None
            import_row = session.execute(
                select(ContactImport)
                .where(
                    ContactImport.tenant_id == job.tenant_id,
                    ContactImport.id == job.resource_id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if job.cancel_requested_at is not None:
                job_cancel_svc.finalize_cancelled_job(
                    session,
                    job,
                    import_row,
                    reason_code="CONTACT_IMPORT_CANCELLED",
                )
                session.commit()
                continue
            job.status = "running"
            job.attempt += 1
            job.lease_generation += 1
            job.lease_until = current + timedelta(seconds=60)
            job.updated_at = current
            job.version += 1
            session.commit()
            return (
                str(job.tenant_id),
                str(job.resource_id),
                str(job.id),
                job.lease_generation,
            )


def _claim_next_validation_job() -> tuple[str, str, str, int] | None:
    return _claim_next_job("contact_import_validate")


def _claim_next_apply_job() -> tuple[str, str, str, int] | None:
    return _claim_next_job("contact_import_apply")


def _row_fingerprint(row: ContactImportRow) -> str:
    return json.dumps(
        {
            "display_name": row.display_name,
            "variables": dict(sorted(row.variables.items())),
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def _validate_rows(
    rows: list[ContactImportRow],
    *,
    current: datetime,
) -> dict[str, int]:
    grouped: dict[str, list[ContactImportRow]] = {}
    error_count = 0
    for row in rows:
        if row.disposition == "error" or row.normalized_contact_ref is None:
            row.disposition = "error"
            row.selected = False
            row.error_codes = row.error_codes or ["PHONE_INVALID"]
            row.updated_at = current
            row.version += 1
            error_count += 1
            continue
        grouped.setdefault(row.normalized_contact_ref, []).append(row)

    valid_count = 0
    duplicate_count = 0
    conflict_groups = 0
    for group in grouped.values():
        ordered = sorted(group, key=lambda item: item.row_number)
        fingerprints = {_row_fingerprint(item) for item in ordered}
        if len(ordered) == 1:
            ordered[0].disposition = "valid"
            ordered[0].selected = True
            ordered[0].error_codes = []
            ordered[0].updated_at = current
            ordered[0].version += 1
            valid_count += 1
            continue
        if len(fingerprints) == 1:
            ordered[0].disposition = "valid"
            ordered[0].selected = True
            ordered[0].error_codes = []
            ordered[0].updated_at = current
            ordered[0].version += 1
            valid_count += 1
            for duplicate in ordered[1:]:
                duplicate.disposition = "duplicate"
                duplicate.selected = False
                duplicate.error_codes = ["DUPLICATE_ROW"]
                duplicate.updated_at = current
                duplicate.version += 1
                duplicate_count += 1
            continue

        selected = [item for item in ordered if item.selected]
        resolved = len(selected) == 1
        if resolved:
            for item in ordered:
                item.updated_at = current
                item.version += 1
                if item.id == selected[0].id:
                    item.disposition = "valid"
                    item.selected = True
                    item.error_codes = []
                else:
                    item.disposition = "duplicate"
                    item.selected = False
                    item.error_codes = [
                        "VARIABLE_CONFLICT",
                        "CONFLICT_NOT_SELECTED",
                    ]
                    duplicate_count += 1
            valid_count += 1
        else:
            for item in ordered:
                item.disposition = "conflict"
                item.error_codes = ["VARIABLE_CONFLICT"]
                item.selected = False
                item.updated_at = current
                item.version += 1
            conflict_groups += 1

    return {
        "total": len(rows),
        "valid": valid_count,
        "error": error_count,
        "duplicate": duplicate_count,
        "conflict": conflict_groups,
    }


def _finalize_import_cancellation(
    tenant_id: str,
    import_id: str,
    job_id: str,
) -> None:
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        row = session.execute(
            select(ContactImport)
            .where(
                ContactImport.tenant_id == tenant_id,
                ContactImport.id == import_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if job is None or row is None or job.status != "running":
            return
        job_cancel_svc.finalize_cancelled_job(
            session,
            job,
            row,
            reason_code="CONTACT_IMPORT_CANCELLED",
        )
        session.commit()


def process_validation_job(
    tenant_id: str,
    import_id: str,
    job_id: str,
    generation: int,
) -> bool:
    current = now()
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        row = session.execute(
            select(ContactImport)
            .where(
                ContactImport.tenant_id == tenant_id,
                ContactImport.id == import_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if (
            job is None
            or row is None
            or job.status != "running"
            or job.lease_generation != generation
            or job.lease_until is None
            or job.lease_until <= current
        ):
            return False
        if job.cancel_requested_at is not None:
            job_cancel_svc.finalize_cancelled_job(
                session,
                job,
                row,
                reason_code="CONTACT_IMPORT_CANCELLED",
            )
            session.commit()
            return True

        member = session.execute(
            select(Membership).where(
                Membership.tenant_id == tenant_id,
                Membership.id == row.initiator_member_id,
            )
        ).scalar_one_or_none()
        tenant = session.get(Tenant, tenant_id)
        current_permissions = permissions(session, tenant_id, row.initiator_member_id)
        required_permissions = {"contacts.import"}
        if row.source_kind != "manual":
            required_permissions.add("files.read")
        if (
            tenant is None
            or tenant.status != "active"
            or member is None
            or member.status != "active"
            or not required_permissions.issubset(current_permissions)
        ):
            row.status = "failed"
            row.version += 1
            row.updated_at = current
            job.status = "failed"
            job.processed = 1
            job.succeeded = 0
            job.failed = 1
            job.error_code = "IMPORT_PERMISSION_REVOKED"
            job.lease_until = None
            job.next_retry_at = None
            job.updated_at = current
            job.version += 1
            session.commit()
            return True

        # 权限门通过后释放 Job 锁；随后行校验事务允许取消请求独立提交。
        session.commit()
        rows = list(
            session.execute(
                select(ContactImportRow)
                .where(
                    ContactImportRow.tenant_id == tenant_id,
                    ContactImportRow.import_id == import_id,
                )
                .order_by(ContactImportRow.row_number)
                .with_for_update()
            )
            .scalars()
            .all()
        )
        counts = _validate_rows(rows, current=current)
        selected_ids = [item.id for item in rows if item.selected]
        row.counts = counts
        row.config_hash = _config_hash(
            parser_version=_parser_version(row.source_kind),
            mapping_hash=_mapping_hash(
                sch.ImportMapping.model_validate(row.mapping)
                if row.mapping is not None
                else None
            ),
            default_region=row.default_region,
            selected_row_ids=selected_ids,
        )
        row.status = "ready"
        row.version += 1
        row.updated_at = current

        # 最终提交前重新读取 Job；取消先到则回滚整批行状态并单独落取消终态。
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        current = now()
        if (
            job is None
            or job.status != "running"
            or job.lease_generation != generation
            or job.lease_until is None
            or job.lease_until <= current
        ):
            session.rollback()
            return False
        if job.cancel_requested_at is not None:
            session.rollback()
            _finalize_import_cancellation(tenant_id, import_id, job_id)
            return True
        job.status = "succeeded"
        job.processed = len(rows)
        job.succeeded = len(rows)
        job.failed = 0
        job.result_resource_type = "contact_import"
        job.result_resource_id = import_id
        job.lease_until = None
        job.updated_at = current
        job.version += 1
        session.commit()
        return True


def resolve_import(
    tenant_id: str,
    import_id: str,
    *,
    expected_version: int,
    body: sch.ResolveContactImportRequest,
) -> dict[str, Any]:
    current = now()
    with db.session() as session:
        row = session.execute(
            select(ContactImport)
            .where(
                ContactImport.tenant_id == tenant_id,
                ContactImport.id == import_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError("VERSION_CONFLICT", "版本冲突", status_code=409)
        if row.status != "ready":
            raise ServiceError("STATE_CONFLICT", "导入尚未完成校验", status_code=409)

        seen_groups: set[str] = set()
        for choice in body.choices:
            if choice.normalized_contact_ref in seen_groups:
                raise ServiceError(INVALID_REQUEST, "同一冲突组只能选择一个行", status_code=400)
            seen_groups.add(choice.normalized_contact_ref)
            group_rows = list(
                session.execute(
                    select(ContactImportRow)
                    .where(
                        ContactImportRow.tenant_id == tenant_id,
                        ContactImportRow.import_id == import_id,
                        ContactImportRow.normalized_contact_ref
                        == choice.normalized_contact_ref,
                        ContactImportRow.disposition == "conflict",
                    )
                    .order_by(ContactImportRow.row_number)
                    .with_for_update()
                )
                .scalars()
                .all()
            )
            chosen = next(
                (
                    item
                    for item in group_rows
                    if item.id == str(choice.row_id)
                ),
                None,
            )
            if chosen is None:
                raise ServiceError(INVALID_REQUEST, "冲突行不属于当前导入组", status_code=400)
            for item in group_rows:
                item.selected = item.id == chosen.id
                item.updated_at = current
                item.version += 1

        session.flush()
        all_conflicts = list(
            session.execute(
                select(ContactImportRow)
                .where(
                    ContactImportRow.tenant_id == tenant_id,
                    ContactImportRow.import_id == import_id,
                    ContactImportRow.disposition == "conflict",
                )
                .order_by(ContactImportRow.row_number)
                .with_for_update()
            )
            .scalars()
            .all()
        )
        conflict_groups: dict[str, list[ContactImportRow]] = {}
        selected_ids: list[str] = []
        for item in all_conflicts:
            if item.normalized_contact_ref:
                conflict_groups.setdefault(
                    item.normalized_contact_ref,
                    [],
                ).append(item)
            if item.selected:
                selected_ids.append(item.id)
        unresolved = {
            group
            for group, items in conflict_groups.items()
            if not any(item.selected for item in items)
        }
        for item in session.execute(
            select(ContactImportRow).where(
                ContactImportRow.tenant_id == tenant_id,
                ContactImportRow.import_id == import_id,
                ContactImportRow.selected.is_(True),
                ContactImportRow.disposition != "conflict",
            )
        ).scalars():
            selected_ids.append(item.id)

        row.counts = {
            **row.counts,
            "conflict": len(unresolved),
        }
        row.config_hash = _config_hash(
            parser_version=_parser_version(row.source_kind),
            mapping_hash=_mapping_hash(
                sch.ImportMapping.model_validate(row.mapping)
                if row.mapping is not None
                else None
            ),
            default_region=row.default_region,
            selected_row_ids=selected_ids,
        )
        row.status = "validating"
        row.version += 1
        row.updated_at = current

        job = JobRun(
            tenant_id=tenant_id,
            kind="contact_import_validate",
            resource_type="contact_import",
            resource_id=import_id,
            initiator_type="member",
            initiator_id=row.initiator_member_id,
            expected_resource_version=row.version,
            status="pending",
            processed=0,
            succeeded=0,
            failed=0,
            attempt=0,
            created_at=current,
            updated_at=current,
            version=1,
        )
        session.add(job)
        session.flush()
        row.validation_job_id = job.id
        session.commit()
        return job_svc.get_job(tenant_id, job.id)


def _confirm_request_hash(
    import_id: str,
    body: sch.ConfirmContactImportRequest,
) -> str:
    encoded = json.dumps(
        {
            "import_id": import_id,
            "source_hash": body.source_hash,
            "config_hash": body.config_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


def _existing_confirm_result(
    session: Session,
    tenant_id: str,
    record: IdempotencyRecord,
) -> dict[str, Any]:
    row = session.get(ContactImport, (tenant_id, record.resource_id))
    if row is None or row.processing_job_id is None:
        raise ServiceError(STATE_CONFLICT, "幂等结果已失效", status_code=409)
    return job_svc.get_job(tenant_id, row.processing_job_id)


def confirm_import(
    tenant_id: str,
    member_id: str,
    import_id: str,
    *,
    expected_version: int,
    body: sch.ConfirmContactImportRequest,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]:
    request_hash = _confirm_request_hash(import_id, body)
    current = now()
    with db.session() as session:
        existing = _idempotency_record(
            session,
            tenant_id,
            member_id,
            idempotency_key,
            operation="contact_import.confirm",
            request_hash=request_hash,
        )
        if existing is not None:
            return _existing_confirm_result(session, tenant_id, existing), False

        row = session.execute(
            select(ContactImport)
            .where(
                ContactImport.tenant_id == tenant_id,
                ContactImport.id == import_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if row.version != expected_version:
            raise ServiceError("VERSION_CONFLICT", "版本冲突", status_code=409)
        if row.status != "ready":
            raise ServiceError(STATE_CONFLICT, "导入尚未准备确认", status_code=409)
        if row.source_hash != body.source_hash or row.config_hash != body.config_hash:
            raise ServiceError(STATE_CONFLICT, "导入 hash 已变化", status_code=409)
        if row.counts.get("conflict", 0) != 0:
            raise ServiceError(STATE_CONFLICT, "仍有未解决的变量冲突", status_code=409)

        job = JobRun(
            tenant_id=tenant_id,
            kind="contact_import_apply",
            resource_type="contact_import",
            resource_id=import_id,
            initiator_type="member",
            initiator_id=member_id,
            expected_resource_version=row.version,
            status="pending",
            processed=0,
            succeeded=0,
            failed=0,
            attempt=0,
            created_at=current,
            updated_at=current,
            version=1,
        )
        session.add(job)
        session.flush()
        row.processing_job_id = job.id
        row.confirmed_by = member_id
        row.status = "processing"
        row.version += 1
        row.updated_at = current
        session.add(
            IdempotencyRecord(
                tenant_id=tenant_id,
                actor_type="member",
                actor_id=member_id,
                operation="contact_import.confirm",
                key=idempotency_key,
                request_hash=request_hash,
                resource_id=import_id,
                http_status=202,
                expires_at=current + timedelta(hours=24),
                created_at=current,
                updated_at=current,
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
                operation="contact_import.confirm",
                request_hash=request_hash,
                current=True,
            )
            if existing is not None:
                return _existing_confirm_result(session, tenant_id, existing), False
            raise ServiceError(STATE_CONFLICT, "导入确认冲突", status_code=409) from exc
        return job_svc.get_job(tenant_id, job.id), True


def process_apply_job(
    tenant_id: str,
    import_id: str,
    job_id: str,
    generation: int,
    *,
    settings: Settings | None = None,
) -> bool:
    resolved_settings = settings or Settings()
    current = now()
    with db.session() as session:
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
        ).scalar_one_or_none()
        row = session.execute(
            select(ContactImport)
            .where(
                ContactImport.tenant_id == tenant_id,
                ContactImport.id == import_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if (
            job is None
            or row is None
            or job.status != "running"
            or job.lease_generation != generation
            or job.lease_until is None
            or job.lease_until <= current
        ):
            return False
        if job.cancel_requested_at is not None:
            job_cancel_svc.finalize_cancelled_job(
                session,
                job,
                row,
                reason_code="CONTACT_IMPORT_CANCELLED",
            )
            session.commit()
            return True

        member = session.execute(
            select(Membership).where(
                Membership.tenant_id == tenant_id,
                Membership.id == row.initiator_member_id,
            )
        ).scalar_one_or_none()
        tenant = session.get(Tenant, tenant_id)
        current_permissions = permissions(session, tenant_id, row.initiator_member_id)
        required_permissions = {"contacts.import"}
        if row.source_kind != "manual":
            required_permissions.add("files.read")
        if (
            tenant is None
            or tenant.status != "active"
            or member is None
            or member.status != "active"
            or not required_permissions.issubset(current_permissions)
        ):
            row.status = "failed"
            row.version += 1
            row.updated_at = current
            job.status = "failed"
            job.processed = 1
            job.succeeded = 0
            job.failed = 1
            job.error_code = "IMPORT_PERMISSION_REVOKED"
            job.lease_until = None
            job.next_retry_at = None
            job.updated_at = current
            job.version += 1
            session.commit()
            return True

        # 权限门通过后释放 Job 锁；联系人写入仍在同一未提交事务中等待最终取消检查。
        session.commit()
        rows = list(
            session.execute(
                select(ContactImportRow)
                .where(
                    ContactImportRow.tenant_id == tenant_id,
                    ContactImportRow.import_id == import_id,
                    ContactImportRow.selected.is_(True),
                    ContactImportRow.disposition.in_(("valid", "conflict")),
                )
                .order_by(ContactImportRow.row_number)
                .with_for_update()
            )
            .scalars()
            .all()
        )
        succeeded = 0
        failed = 0
        added_errors = 0
        for item in rows:
            if item.contact_id is not None:
                succeeded += 1
                continue
            try:
                phone = decrypt_import_phone(
                    item.phone_ciphertext or "",
                    context=_phone_context(tenant_id, import_id, item.id),
                    settings=resolved_settings,
                )
            except ImportSecretError:
                item.disposition = "error"
                item.selected = False
                item.error_codes = ["PHONE_SNAPSHOT_INVALID"]
                item.updated_at = current
                item.version += 1
                failed += 1
                added_errors += 1
                continue

            contact = session.execute(
                select(Contact).where(
                    Contact.tenant_id == tenant_id,
                    Contact.phone_e164 == phone,
                )
            ).scalar_one_or_none()
            if contact is not None and contact.erased_at is not None:
                item.disposition = "error"
                item.selected = False
                item.error_codes = ["CONTACT_ERASED"]
                item.updated_at = current
                item.version += 1
                failed += 1
                added_errors += 1
                continue
            if contact is None:
                contact = Contact(
                    tenant_id=tenant_id,
                    phone_e164=phone,
                    display_name=item.display_name,
                    tags=[],
                    source="manual_import",
                    suppressed=False,
                    created_at=current,
                    updated_at=current,
                    version=1,
                )
                try:
                    with session.begin_nested():
                        session.add(contact)
                        session.flush()
                except IntegrityError:
                    contact = session.execute(
                        select(Contact).where(
                            Contact.tenant_id == tenant_id,
                            Contact.phone_e164 == phone,
                        )
                    ).scalar_one_or_none()
                    if contact is None or contact.erased_at is not None:
                        item.disposition = "error"
                        item.selected = False
                        item.error_codes = ["CONTACT_CREATE_CONFLICT"]
                        item.updated_at = current
                        item.version += 1
                        failed += 1
                        added_errors += 1
                        continue
            item.contact_id = contact.id
            item.updated_at = current
            item.version += 1
            succeeded += 1

        counts = dict(row.counts)
        counts["valid"] = max(
            0,
            int(counts.get("valid", 0)) - added_errors,
        )
        counts["error"] = int(counts.get("error", 0)) + added_errors
        row.counts = counts
        row.status = "completed"
        row.version += 1
        row.updated_at = current

        # 最终 Job 锁观察到取消时回滚全部未提交联系人，再以独立事务完成资源取消。
        job = session.execute(
            select(JobRun)
            .where(JobRun.tenant_id == tenant_id, JobRun.id == job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        current = now()
        if (
            job is None
            or job.status != "running"
            or job.lease_generation != generation
            or job.lease_until is None
            or job.lease_until <= current
        ):
            session.rollback()
            return False
        if job.cancel_requested_at is not None:
            session.rollback()
            _finalize_import_cancellation(tenant_id, import_id, job_id)
            return True
        job.status = "succeeded"
        job.processed = len(rows)
        job.succeeded = succeeded
        job.failed = failed
        job.result_resource_type = "contact_import"
        job.result_resource_id = import_id
        job.lease_until = None
        job.updated_at = current
        job.version += 1
        session.commit()
        return True
