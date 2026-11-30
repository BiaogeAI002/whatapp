"""F07.03 translation request/response DTOs."""

from typing import Literal

from pydantic import BaseModel, Field


class CreateTranslationRequest(BaseModel):
    """只接受目标语言；原文一律由服务端按租户读取消息快照。"""

    source_channel: Literal["whatsapp"] = "whatsapp"
    target_locale: str = Field(
        min_length=2,
        max_length=16,
        pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$",
    )


class TranslationView(BaseModel):
    """翻译任务视图；译文只在成功/已确认时出现，且永不自动外发。"""

    job_id: str
    message_id: str
    source_channel: str
    target_locale: str
    translated_text: str | None
    provider: str | None
    status: Literal["pending", "running", "succeeded", "failed"]
    error_code: str | None
    confirmed_at: str | None
    created_at: str
    version: int
