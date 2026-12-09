import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime
from sqlmodel import Field, SQLModel

from app.agent.ui_messages import UIMessage


def get_datetime_utc() -> datetime:
    return datetime.now(timezone.utc)


class ChatBase(SQLModel):
    title: str | None = Field(default=None, max_length=255)


class Chat(ChatBase, table=True):
    # Also the LangGraph thread_id: the chat's messages live in the checkpointer.
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    # Set while a run is generating; the only durable run state. Everything
    # else about a run lives in Redis (run:{id} hash, events, heartbeat).
    # Cleared by the worker when it finishes, or by GET /chats/{id} when the
    # worker's heartbeat is gone.
    active_run_id: uuid.UUID | None = Field(default=None)
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )
    updated_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )


class ChatDetailPublic(ChatBase):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    messages: list[UIMessage]
    active_run_id: uuid.UUID | None
