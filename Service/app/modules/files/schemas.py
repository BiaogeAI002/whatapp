"""F20.01-A strict private upload DTOs."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

# 上传 MIME 白名单按用途分支：联系人导入仍是 CSV/XLS/XLSX；出站媒体只收
# image/document 闭集，权威判定在扫描后的 detected_mime（探测前 document 只放 PDF）。
CONTACT_IMPORT_MIMES = frozenset(
    {
        "text/csv",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
)
MESSAGE_ATTACHMENT_IMAGE_MIMES = frozenset({"image/jpeg", "image/png", "image/webp"})
MESSAGE_ATTACHMENT_DOCUMENT_MIMES = frozenset({"application/pdf"})
MESSAGE_ATTACHMENT_MIMES = (
    MESSAGE_ATTACHMENT_IMAGE_MIMES | MESSAGE_ATTACHMENT_DOCUMENT_MIMES
)
ALLOWED_UPLOAD_MIMES = CONTACT_IMPORT_MIMES  # 兼容旧引用：仍只代表联系人导入
UPLOAD_MIMES_BY_PURPOSE = {
    "contact_import": CONTACT_IMPORT_MIMES,
    "message_attachment": MESSAGE_ATTACHMENT_MIMES,
}


class UploadIntentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    filename: str = Field(min_length=1, max_length=255)
    mime: str = Field(min_length=1, max_length=100)
    size_bytes: int = Field(gt=0)
    purpose: Literal["contact_import", "message_attachment"]

    @field_validator("filename")
    @classmethod
    def filename_is_display_name_only(cls, value: str) -> str:
        if "/" in value or "\\" in value or "\x00" in value:
            raise ValueError("filename must be a display name without path segments")
        return value

    @field_validator("mime")
    @classmethod
    def normalize_mime(cls, value: str) -> str:
        return value.lower()


class UploadIntentView(BaseModel):
    file_id: UUID
    upload_url: str
    expires_at: str
    version: int = Field(ge=1)


class CompleteFileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class FileReferenceView(BaseModel):
    type: Literal["contact_import", "export"]
    id: UUID
    status: str


class FileView(BaseModel):
    id: UUID
    purpose: Literal["contact_import", "export"]
    filename: str
    declared_mime: str
    detected_mime: str | None
    size_bytes: int = Field(ge=1)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    status: Literal[
        "pending_upload",
        "quarantined",
        "scanning",
        "ready",
        "rejected",
        "retrying",
        "failed",
        "deleted",
    ]
    scan_engine: str | None
    scan_checked_at: str | None
    error_code: str | None
    references: list[FileReferenceView]
    expires_at: str | None
    created_at: str
    updated_at: str
    version: int = Field(ge=1)


class MessageAttachmentLibraryView(BaseModel):
    """D11：本人外发附件历史项；只暴露列表所需元数据。

    不复用 FileView：不返回 purpose/status/成员 ID、存储键、sha256、扫描细节、
    引用关系或 URL；列表只表示文件符合筛选，不授权向某个会话发送。
    """

    model_config = ConfigDict(extra="forbid")

    id: UUID
    filename: str
    detected_mime: Literal[
        "image/jpeg",
        "image/png",
        "image/webp",
        "application/pdf",
    ]
    size_bytes: int = Field(ge=1)
    created_at: str
