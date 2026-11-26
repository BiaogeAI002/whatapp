"""D11：本人外发附件历史列表（只读，不签票据，不复用 /files）。

范围由 Arch 设计稿钉死：
- 固定 `tenant_id=当前租户 AND created_by=当前成员 AND purpose='message_attachment'
  AND status='ready'`，再按发送端 MIME 白名单与大小上限过滤；
- 只列元数据，不返回成员 ID、存储键、hash、provider 元数据、URL 或凭据；
- `(created_at DESC, id DESC)` 键集分页，游标 HMAC 签名并绑定租户、成员、
  列表版本与过滤参数；不依赖上一页文件仍可见；
- 列表不代表可发送：发送端仍实时校验会话、联系人、连接、能力、文件状态与额度。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import LargeBinary, and_, cast, or_, select

from app.core.errors import INVALID_REQUEST
from app.db import session as db_session
from app.modules.files.models import FileRecord
from app.modules.files.schemas import MESSAGE_ATTACHMENT_MIMES
from app.modules.identity.services.common import ServiceError, iso

_LIST_VERSION = "message-attachments-v1"
_CURSOR_VERSION = 1
_BAD_CURSOR = "游标无效"
_CURSOR_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"
# 编码器只会产出无填充 Base64URL（字母表 A-Za-z0-9-_）。
_CURSOR_ALPHABET = re.compile(r"^[A-Za-z0-9_-]+$")


def _fingerprint(*, tenant_id: str, member_id: str, max_bytes: int) -> str:
    """游标作用域：换租户、换成员、改过滤参数（MIME 集合/大小上限）都不可串用。"""
    payload = json.dumps(
        {
            "v": _CURSOR_VERSION,
            "list": _LIST_VERSION,
            "tenant_id": tenant_id,
            "member_id": member_id,
            "mimes": sorted(MESSAGE_ATTACHMENT_MIMES),
            "max_bytes": max_bytes,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _encode_cursor(
    created_at: datetime, anchor_id: str, fingerprint: str, secret: str
) -> str:
    payload = json.dumps(
        {
            "v": _CURSOR_VERSION,
            "at": iso(created_at),
            "id": anchor_id,
            "fp": fingerprint,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    signature = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(payload + b"." + signature.encode()).decode().rstrip("=")


def _decode_cursor(
    cursor: str, fingerprint: str, secret: str
) -> tuple[datetime, str]:
    try:
        # 只接受 _encode_cursor 会产出的那一种写法：解析器能容忍的等价拼写
        # （标准字母表 +/、补 = 填充、任意多余字符）都按畸形游标 400，
        # 否则「畸形游标 → 400」这条契约就有洞。
        if not _CURSOR_ALPHABET.match(cursor):
            raise ValueError
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded)
        if base64.urlsafe_b64encode(raw).decode().rstrip("=") != cursor:
            raise ValueError
        payload, separator, signature = raw.rpartition(b".")
        if not separator:
            raise ValueError
        expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected.encode()):
            raise ValueError
        data = json.loads(payload)
        if data.get("v") != _CURSOR_VERSION or data.get("fp") != fingerprint:
            raise ValueError
        created_at = datetime.strptime(str(data["at"]), _CURSOR_TIME_FORMAT)
        anchor_id = str(uuid.UUID(str(data["id"])))
    except (
        ValueError,
        TypeError,
        KeyError,
        binascii.Error,
        json.JSONDecodeError,
    ) as exc:
        raise ServiceError(INVALID_REQUEST, _BAD_CURSOR, status_code=400) from exc
    return created_at, anchor_id


def list_own_ready_attachments(
    *,
    tenant_id: str,
    member_id: str,
    limit: int,
    cursor: str | None,
    max_bytes: int,
    secret: str,
) -> tuple[list[dict[str, Any]], str | None]:
    fingerprint = _fingerprint(
        tenant_id=tenant_id, member_id=member_id, max_bytes=max_bytes
    )
    # MIME 白名单必须字节精确：detected_mime 的 collation 是 utf8mb4_0900_ai_ci，
    # 直接 IN 会把 'IMAGE/PNG'、'image/png ' 也算命中，随后在响应 Literal
    # 反序列化时 500。这里 CAST 成二进制，让非规范写法在 LIMIT 与分页之前就被
    # 排除；不改列 collation，也不把 G6 迁移绑进本笔。
    exact_mimes = [mime.encode() for mime in sorted(MESSAGE_ATTACHMENT_MIMES)]
    conditions = [
        FileRecord.tenant_id == tenant_id,
        FileRecord.created_by == member_id,
        FileRecord.purpose == "message_attachment",
        FileRecord.status == "ready",
        cast(FileRecord.detected_mime, LargeBinary).in_(exact_mimes),
        FileRecord.size_bytes <= max_bytes,
    ]
    if cursor is not None:
        anchor_at, anchor_id = _decode_cursor(cursor, fingerprint, secret)
        # 键集分页：只按上一页末项的排序键续读，不要求该行仍可见。
        conditions.append(
            or_(
                FileRecord.created_at < anchor_at,
                and_(
                    FileRecord.created_at == anchor_at,
                    FileRecord.id < anchor_id,
                ),
            )
        )
    with db_session() as session:
        rows = list(
            session.execute(
                select(FileRecord)
                .where(*conditions)
                .order_by(FileRecord.created_at.desc(), FileRecord.id.desc())
                .limit(limit + 1)
            )
            .scalars()
            .all()
        )
    page = rows[:limit]
    next_cursor = (
        _encode_cursor(page[-1].created_at, page[-1].id, fingerprint, secret)
        if len(rows) > limit and page
        else None
    )
    return (
        [
            {
                "id": row.id,
                "filename": row.filename,
                "detected_mime": row.detected_mime,
                "size_bytes": row.size_bytes,
                "created_at": iso(row.created_at),
            }
            for row in page
        ],
        next_cursor,
    )
