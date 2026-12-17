import base64
import binascii
import uuid
from datetime import datetime, timezone

from pydantic import BaseModel, ValidationError
from sqlalchemy import DateTime, Index
from sqlmodel import Field, SQLModel

from app.agent.ui_messages import UIMessage


def get_datetime_utc() -> datetime:
    return datetime.now(timezone.utc)


class User(SQLModel, table=True):
    """Someone who signed in with Google. There are no passwords: Google's
    `sub` (stable per Google account) is the identity; email and name are
    copied from the ID token at each sign-in."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    google_sub: str = Field(unique=True, max_length=255)
    email: str = Field(max_length=255)
    full_name: str | None = Field(default=None, max_length=255)
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
    )


class PrivateLogin(SQLModel):
    email: str = Field(max_length=255)
    full_name: str | None = Field(default=None, max_length=255)


class UserPublic(SQLModel):
    id: uuid.UUID
    email: str
    full_name: str | None


class ChatBase(SQLModel):
    title: str | None = Field(default=None, max_length=255)


class Chat(ChatBase, table=True):
    # Backs GET /chats: a user's chats, keyset paged in (updated_at, id) order.
    __table_args__ = (
        Index("ix_chat_user_id_updated_at_id", "user_id", "updated_at", "id"),
    )

    # Also the LangGraph thread_id: the chat's messages live in the checkpointer.
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    # The owner: only they can see or use the chat.
    user_id: uuid.UUID = Field(foreign_key="user.id", ondelete="CASCADE")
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


class PrivateChatCreate(ChatBase):
    # Defaults to now; set by e2e tests to control list order.
    updated_at: datetime | None = None


class ChatPublic(ChatBase):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class ChatsPublic(SQLModel):
    data: list[ChatPublic]
    # Pass as `cursor` to get the next page; null on the last page.
    next_cursor: str | None


class ChatRequest(BaseModel):
    """Body of POST /chats: what useChat's default transport sends (`id`,
    `messages`, `trigger`, `messageId`; extra fields ignored).

    `id` is the chat's id, picked by the client. Only the last message is
    used: the new user message. The rest of the history is already in the
    chat's thread.
    """

    id: uuid.UUID
    messages: list[UIMessage] = Field(min_length=1)


class InvalidCursorError(ValueError):
    pass


class ChatCursor(BaseModel):
    """Position in the GET /chats order: the last row's (updated_at, id)."""

    updated_at: datetime
    id: uuid.UUID

    @classmethod
    def after(cls, chat: Chat) -> "ChatCursor":
        return cls(updated_at=chat.updated_at, id=chat.id)

    def encode(self) -> str:
        raw = self.model_dump_json().encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    @classmethod
    def decode(cls, token: str) -> "ChatCursor":
        try:
            raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
            cursor = cls.model_validate_json(raw)
        except (binascii.Error, ValueError, ValidationError) as e:
            raise InvalidCursorError(token) from e
        if cursor.updated_at.tzinfo is None:
            raise InvalidCursorError(token)
        return cursor
