import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app import crud
from app.agent.ui_messages import to_ui_messages
from app.api.deps import GraphDep, RedisDep, SessionDep
from app.models import (
    ChatCursor,
    ChatDetailPublic,
    ChatPublic,
    ChatsPublic,
    InvalidCursorError,
)

router = APIRouter(prefix="/chats", tags=["chats"])


@router.get("")
async def read_chats(
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: str | None = None,
) -> ChatsPublic:
    """
    List chats, most recently updated first (ties broken by id).

    Cursor paged: pass the response's `next_cursor` as `cursor` for the next
    page; it is `null` on the last page. Messages and `active_run_id` are not
    included: get them from `GET /chats/{chat_id}`.
    """
    after = None
    if cursor is not None:
        try:
            after = ChatCursor.decode(cursor)
        except InvalidCursorError:
            raise HTTPException(status_code=422, detail="Invalid cursor") from None
    chats, next_cursor = await crud.list_chats(
        session=session, limit=limit, cursor=after
    )
    return ChatsPublic(
        data=[ChatPublic.model_validate(chat) for chat in chats],
        next_cursor=next_cursor.encode() if next_cursor else None,
    )


@router.get("/{chat_id}")
async def read_chat(
    session: SessionDep, redis: RedisDep, graph: GraphDep, chat_id: uuid.UUID
) -> ChatDetailPublic:
    """
    Get a chat with its saved messages and the run in progress, if any.

    `messages` is the chat's LangGraph thread state (its latest checkpoint) as
    AI SDK UIMessages. During a run it includes the new user message but not
    the reply being generated: if `active_run_id` is set, the client joins
    `GET /chats/{chat_id}/runs/{active_run_id}/stream` to replay and follow it.
    """
    chat = await crud.get_chat(session=session, chat_id=chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    # Resolve the run first: a run that finishes in between has already saved
    # its final checkpoint, so the state read below includes its reply.
    active_run_id = await crud.resolve_active_run(
        session=session, redis=redis, chat=chat
    )
    messages = await crud.get_chat_messages(graph=graph, chat_id=chat.id)

    return ChatDetailPublic.model_validate(
        chat,
        update={"messages": to_ui_messages(messages), "active_run_id": active_run_id},
    )
