"""F11.01-C 活动媒体的共享校验：复用 F20 私有文件与 F06.02 能力判定。

只做只读判定，不写行、不调 provider。契约见 docs/api/API-CONTRACT.md 的
API11 F11.01-C 段：媒体只能按 tenant+file_id 从私有存储读取，跨租户与不存在
同形；文件用途/MIME/大小一律以扫描后的 detected_mime/size_bytes 为准。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.outbound import _effective_send_media
from app.modules.files.models import FileRecord
from app.modules.files.schemas import MESSAGE_ATTACHMENT_MIMES


def campaign_media_file_id(campaign: Any) -> str | None:
    """快照里的媒体软引用；旧快照/无媒体预设一律 None（恒返键由 DTO 层补）。"""

    content = getattr(campaign, "content", None)
    if not isinstance(content, dict):
        return None
    preset = content.get("content_preset")
    if not isinstance(preset, dict):
        return None
    value = preset.get("media_file_id")
    return str(value) if value else None


def connection_send_media(
    session: Session,
    *,
    tenant_id: str,
    connection_id: str,
) -> str:
    """连接级媒体能力；连接或 provider 缺失一律按未验证处理（fail-closed）。"""

    connection = session.get(BusinessConnection, (tenant_id, connection_id))
    if connection is None:
        return "unverified"
    provider = session.get(
        ProviderConfig,
        (tenant_id, connection.provider_config_id),
    )
    return _effective_send_media(provider)


def media_file_problem(
    session: Session,
    *,
    tenant_id: str,
    file_id: str,
    settings: Settings,
) -> str | None:
    """返回 None 表示可用于外发；否则返回确定原因码供各调用点映射错误。"""

    row = session.get(FileRecord, (tenant_id, file_id))
    if row is None:
        return "missing"
    if row.purpose != "message_attachment":
        return "purpose"
    if row.status != "ready":
        return "not_ready"
    if row.detected_mime not in MESSAGE_ATTACHMENT_MIMES:
        return "type"
    if row.size_bytes > settings.file_upload_max_bytes:
        return "size"
    return None
