"""F07.01-B 公开访客 DTO（不含 tenant/成员/内部 message id）。"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class VisitorSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    site_slug: str = Field(min_length=1, max_length=80)
    tab_id: UUID
    privacy_version: str = Field(min_length=1, max_length=40)


class VisitorSessionView(BaseModel):
    session_id: UUID
    token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_at: datetime
    privacy_version: str


class PublicVisitorConversationView(BaseModel):
    id: UUID
    status: Literal["open", "assigned", "waiting", "resolved", "closed"]
    last_message_seq: int = Field(ge=0)
    last_message_at: datetime | None
    created_at: datetime


class PublicVisitorMessageView(BaseModel):
    seq: int = Field(ge=1)
    sender_type: Literal["visitor", "member"]
    text: str
    occurred_at: datetime


class VisitorInquiryView(BaseModel):
    conversation: PublicVisitorConversationView
    message: PublicVisitorMessageView


class VisitorTimelineView(BaseModel):
    conversation: PublicVisitorConversationView
    messages: list[PublicVisitorMessageView]
    next_after_seq: int | None


class VisitorReadView(BaseModel):
    read_seq: int = Field(ge=0)


class VisitorMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    client_message_id: UUID
    text: str = Field(min_length=1, max_length=4096)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text 不能为空白")
        return value


class VisitorReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    through_seq: int = Field(ge=1)
