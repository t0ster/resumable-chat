import uuid
from typing import Any

from fastapi import APIRouter, HTTPException

from app import crud
from app.agent.ui_messages import to_ui_messages
from app.api.deps import GraphDep, RedisDep, SessionDep
from app.models import ChatDetailPublic

router = APIRouter(prefix="/chats", tags=["chats"])


@router.get("/{chat_id}", response_model=ChatDetailPublic)
def read_chat(
    session: SessionDep, redis: RedisDep, graph: GraphDep, chat_id: uuid.UUID
) -> Any:
    """
    Get a chat with its saved messages and the run in progress, if any.

    `messages` is the chat's LangGraph thread state (its latest checkpoint) as
    AI SDK UIMessages. During a run it includes the new user message but not
    the reply being generated: if `active_run_id` is set, the client joins
    `GET /chats/{chat_id}/runs/{active_run_id}/stream` to replay and follow it.
    """
    # Sync on purpose: FastAPI runs it in a worker thread, where the
    # AsyncPostgresSaver's sync methods are allowed (they block on its loop).
    chat = crud.get_chat(session=session, chat_id=chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    # Resolve the run first: a run that finishes in between has already saved
    # its final checkpoint, so the state read below includes its reply.
    active_run_id = crud.resolve_active_run(session=session, redis=redis, chat=chat)
    messages = crud.get_chat_messages(graph=graph, chat_id=chat.id)

    return ChatDetailPublic(
        id=chat.id,
        title=chat.title,
        created_at=chat.created_at,
        updated_at=chat.updated_at,
        messages=to_ui_messages(messages),
        active_run_id=active_run_id,
    )
