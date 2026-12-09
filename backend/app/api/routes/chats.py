import uuid
from typing import Any

from fastapi import APIRouter, HTTPException

from app import crud
from app.api.deps import RedisDep, SessionDep
from app.models import ChatDetailPublic, ChatMessagePublic

router = APIRouter(prefix="/chats", tags=["chats"])


@router.get("/{chat_id}", response_model=ChatDetailPublic)
def read_chat(session: SessionDep, redis: RedisDep, chat_id: uuid.UUID) -> Any:
    """
    Get a chat with its saved messages and the run in progress, if any.

    `messages` holds only completed messages. If `active_run_id` is set, the
    client joins `GET /chats/{chat_id}/runs/{active_run_id}/stream` to replay
    and follow the assistant message being generated.
    """
    chat = crud.get_chat(session=session, chat_id=chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    # Resolve the run first: a run that finishes in between has already saved
    # its message, so the message list read below includes it.
    active_run_id = crud.resolve_active_run(session=session, redis=redis, chat=chat)
    messages = crud.list_chat_messages(session=session, chat_id=chat.id)

    return ChatDetailPublic(
        id=chat.id,
        title=chat.title,
        created_at=chat.created_at,
        updated_at=chat.updated_at,
        messages=[ChatMessagePublic.model_validate(m) for m in messages],
        active_run_id=active_run_id,
    )
