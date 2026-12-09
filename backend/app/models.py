import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from sqlalchemy import JSON, Column, DateTime
from sqlmodel import Field, Relationship, SQLModel


def get_datetime_utc() -> datetime:
    return datetime.now(timezone.utc)


class MessageRole(str, Enum):
    system = "system"
    user = "user"
    assistant = "assistant"


class RunStatus(str, Enum):
    running = "running"
    success = "success"
    error = "error"
    cancelled = "cancelled"


# ---------- Chat ----------


class ChatBase(SQLModel):
    title: str | None = Field(default=None, max_length=255)


class Chat(ChatBase, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    # Set while a run is generating. Cleared by the worker when it finishes,
    # or by GET /chats/{id} when the worker's heartbeat is gone.
    active_run_id: uuid.UUID | None = Field(default=None)
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )
    updated_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )
    messages: list["ChatMessage"] = Relationship(
        back_populates="chat", cascade_delete=True
    )
    runs: list["Run"] = Relationship(back_populates="chat", cascade_delete=True)


# ---------- Messages (stored in AI SDK UIMessage shape) ----------


class ChatMessage(SQLModel, table=True):
    __tablename__ = "chat_message"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    chat_id: uuid.UUID = Field(
        foreign_key="chat.id", nullable=False, ondelete="CASCADE", index=True
    )
    role: MessageRole
    # UIMessage parts, e.g. [{"type": "text", "text": "..."}]
    parts: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        index=True,
    )
    chat: Chat | None = Relationship(back_populates="messages")


class ChatMessagePublic(SQLModel):
    id: uuid.UUID
    role: MessageRole
    parts: list[dict[str, Any]]
    created_at: datetime


# ---------- Runs ----------


class Run(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    chat_id: uuid.UUID = Field(
        foreign_key="chat.id", nullable=False, ondelete="CASCADE", index=True
    )
    status: RunStatus = RunStatus.running
    # ID the streamed assistant message uses; the saved message gets the same ID
    # so the client can merge instead of duplicating.
    assistant_message_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    error: str | None = Field(default=None, max_length=1000)
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )
    finished_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
    )
    chat: Chat | None = Relationship(back_populates="runs")


# ---------- API responses ----------


class ChatDetailPublic(ChatBase):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    messages: list[ChatMessagePublic]
    # Non-null means a run is in progress: join
    # GET /chats/{id}/runs/{active_run_id}/stream to follow it.
    active_run_id: uuid.UUID | None


class HealthMessage(SQLModel):
    message: str
