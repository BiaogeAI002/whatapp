"""F07.01-A web-support request and response DTOs."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class VisitorConversationView(BaseModel):
    id: UUID
    visitor_session_id: UUID
    visitor_label: str
    publication_id: UUID | None
    previous_conversation_id: UUID | None
    assignee_id: UUID | None
    status: Literal["open", "assigned", "waiting", "resolved", "closed"]
    last_message_seq: int = Field(ge=0)
    last_message_at: datetime | None
    unread_count: int = Field(ge=0)
    my_read_seq: int = Field(ge=0)
    hidden_before_seq: int = Field(ge=0)
    version: int = Field(ge=1)


class VisitorMessageView(BaseModel):
    id: UUID
    conversation_id: UUID
    sender_type: Literal["visitor", "member"]
    sender_id: UUID
    client_message_id: UUID
    seq: int = Field(ge=1)
    text: str
    occurred_at: datetime
    version: int = Field(ge=1)


class TransferConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    membership_id: UUID


class CreateMemberMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    client_message_id: UUID
    text: str = Field(min_length=1, max_length=4096)


class MessageCursorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: UUID
