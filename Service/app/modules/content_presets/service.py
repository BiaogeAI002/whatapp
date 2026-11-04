"""Tenant-local reusable campaign content presets."""

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import db
from app.core.errors import (
    RESOURCE_NOT_FOUND,
    STATE_CONFLICT,
    VALIDATION_FAILED,
    VERSION_CONFLICT,
)
from app.modules.content_presets.models import ContentPreset
from app.modules.identity.repository import created_at_cursor_page
from app.modules.identity.services.common import ServiceError, now

_NOT_FOUND = "内容预设不存在"
_NAME_CONFLICT = "NAME_CONFLICT"
_PLACEHOLDER = re.compile(r"\{\{([a-z][a-z0-9_]{0,31})\}\}")


def _view(row: ContentPreset) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "body": row.body,
        "locale": row.locale,
        "variable_keys": row.variable_keys,
        "version": row.version,
        "enabled": row.enabled,
        "provider_approved": False,
    }


def _validate_body(body: str, variable_keys: list[str]) -> None:
    found = list(dict.fromkeys(_PLACEHOLDER.findall(body)))
    remainder = _PLACEHOLDER.sub("", body)
    if "{{" in remainder or "}}" in remainder:
        raise ServiceError(VALIDATION_FAILED, "占位符格式无效", status_code=422)
    if set(found) != set(variable_keys):
        raise ServiceError(
            VALIDATION_FAILED,
            "variable_keys 必须与正文占位符完全一致",
            status_code=422,
        )


def list_presets(
    tenant_id: str,
    *,
    q: str | None,
    enabled: bool | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    normalized_q = q.strip() if q and q.strip() else None
    conditions = [ContentPreset.tenant_id == tenant_id]
    if enabled is not None:
        conditions.append(ContentPreset.enabled == enabled)
    if normalized_q:
        term = (
            normalized_q.replace("!", "!!")
            .replace("%", "!%")
            .replace("_", "!_")
        )
        conditions.append(ContentPreset.name.like(f"%{term}%", escape="!"))
    with db.session() as session:
        rows, next_cursor = created_at_cursor_page(
            session,
            ContentPreset,
            tenant_id,
            limit=limit,
            cursor=cursor,
            extra_conditions=conditions[1:],
            cursor_conditions=conditions[1:],
        )
        return [_view(row) for row in rows], next_cursor


def get_preset(tenant_id: str, preset_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.get(ContentPreset, (tenant_id, preset_id))
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        return _view(row)


def create_preset(
    tenant_id: str,
    member_id: str,
    *,
    name: str,
    body: str,
    locale: str,
    variable_keys: list[str],
) -> dict[str, Any]:
    _validate_body(body, variable_keys)
    with db.session() as session:
        row = ContentPreset(
            tenant_id=tenant_id,
            name=name,
            body=body,
            locale=locale,
            variable_keys=variable_keys,
            media_file_id=None,
            enabled=True,
            created_by=member_id,
        )
        session.add(row)
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise ServiceError(
                _NAME_CONFLICT,
                "内容预设名称已存在",
                status_code=409,
            ) from exc
        return _view(row)


def patch_preset(
    tenant_id: str,
    preset_id: str,
    *,
    expected_version: int,
    changes: dict[str, Any],
) -> dict[str, Any]:
    with db.session() as session:
        row = session.execute(
            select(ContentPreset)
            .where(
                ContentPreset.tenant_id == tenant_id,
                ContentPreset.id == preset_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if not row.enabled:
            raise ServiceError(STATE_CONFLICT, "内容预设已归档", status_code=409)
        if row.version != expected_version:
            raise ServiceError(VERSION_CONFLICT, "内容预设版本已变化", status_code=409)
        body = changes.get("body", row.body)
        variable_keys = changes.get("variable_keys", row.variable_keys)
        _validate_body(body, variable_keys)
        row.name = changes.get("name", row.name)
        row.body = body
        row.locale = changes.get("locale", row.locale)
        row.variable_keys = variable_keys
        row.version += 1
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise ServiceError(
                _NAME_CONFLICT,
                "内容预设名称已存在",
                status_code=409,
            ) from exc
        return _view(row)


def archive_preset(tenant_id: str, preset_id: str) -> None:
    with db.session() as session:
        row = session.execute(
            select(ContentPreset)
            .where(
                ContentPreset.tenant_id == tenant_id,
                ContentPreset.id == preset_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ServiceError(RESOURCE_NOT_FOUND, _NOT_FOUND, status_code=404)
        if row.enabled:
            row.enabled = False
            row.archived_at = now()
            session.commit()
