import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response, StreamingResponse

from app import crud
from app.agent import runs
from app.agent.ui_messages import to_human_message, to_ui_messages
from app.agent.ui_stream import UI_MESSAGE_STREAM_HEADERS, to_ui_message_sse
from app.api.deps import (
    CurrentUser,
    GraphDep,
    RedisDep,
    SessionDep,
    SessionFactoryDep,
)
from app.models import (
    ChatCursor,
    ChatDetailPublic,
    ChatPublic,
    ChatRequest,
    ChatsPublic,
    InvalidCursorError,
)

# Every route needs a signed-in user (401 otherwise) and sees only their
# chats: another user's chat answers 404, as if it didn't exist.
router = APIRouter(
    prefix="/chats",
    tags=["chats"],
    responses={401: {"description": "Not signed in"}},
)


@router.get("")
async def read_chats(
    session: SessionDep,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: str | None = None,
) -> ChatsPublic:
    """
    List your chats, most recently updated first (ties broken by id).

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
        session=session, owner_id=user.id, limit=limit, cursor=after
    )
    return ChatsPublic(
        data=[ChatPublic.model_validate(chat) for chat in chats],
        next_cursor=next_cursor.encode() if next_cursor else None,
    )


@router.get("/{chat_id}")
async def read_chat(
    session: SessionDep,
    user: CurrentUser,
    redis: RedisDep,
    graph: GraphDep,
    chat_id: uuid.UUID,
) -> ChatDetailPublic:
    """
    Get a chat with its saved messages and the run in progress, if any.

    `messages` is the chat's LangGraph thread state (its latest checkpoint) as
    AI SDK UIMessages. During a run it includes the new user message but not
    the reply being generated: if `active_run_id` is set, the client joins
    `GET /chats/{chat_id}/stream` to replay and follow it.
    """
    chat = await crud.get_chat(session=session, chat_id=chat_id, owner_id=user.id)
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


@router.post(
    "",
    response_class=StreamingResponse,
    responses={
        200: {"content": {"text/event-stream": {}}},
        404: {"description": "The id is another user's chat"},
        409: {"description": "Chat already has a run in progress"},
    },
)
async def create_chat_stream(
    session: SessionDep,
    user: CurrentUser,
    session_factory: SessionFactoryDep,
    redis: RedisDep,
    graph: GraphDep,
    body: ChatRequest,
) -> StreamingResponse:
    """
    Send a user message and stream the reply as an AI SDK UI message stream.

    The body is useChat's default request: `id` is the chat's id, and only
    the last message (the new user message) is used. A chat that does not
    exist yet is created. The reply is generated in the background: closing
    this response does not stop it, and `GET /chats/{chat_id}` shows it as
    `active_run_id` until it ends.
    """
    try:
        message = to_human_message(body.messages[-1])
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    # useChat picks the chat id on the client: the first message creates it.
    chat = await crud.get_or_create_chat(
        session=session, chat_id=body.id, owner_id=user.id
    )
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    if await crud.resolve_active_run(session=session, redis=redis, chat=chat):
        raise HTTPException(status_code=409, detail="Chat has a run in progress")
    try:
        run_id = await runs.start_run(
            session=session,
            session_factory=session_factory,
            redis=redis,
            graph=graph,
            chat=chat,
            message=message,
        )
    except runs.RunConflictError:
        raise HTTPException(status_code=409, detail="Chat has a run in progress")
    # FastAPI keeps yield dependencies open until the response has streamed:
    # close the session now, so the transaction opened
    # doesn't hold a pooled connection for the whole reply.
    await session.close()
    return StreamingResponse(
        to_ui_message_sse(runs.read_events(redis, run_id)),
        media_type="text/event-stream",
        headers=UI_MESSAGE_STREAM_HEADERS,
    )


@router.get(
    "/{chat_id}/stream",
    response_class=StreamingResponse,
    responses={
        200: {"content": {"text/event-stream": {}}},
        204: {"description": "Chat has no run in progress"},
        404: {"description": "Chat not found"},
    },
)
async def read_chat_stream(
    session: SessionDep, user: CurrentUser, redis: RedisDep, chat_id: uuid.UUID
) -> Response:
    """
    Rejoin the chat's run in progress: its whole reply so far, then live
    until it ends, as an AI SDK UI message stream.

    204 if there is none (what useChat's `resume` expects).
    """
    chat = await crud.get_chat(session=session, chat_id=chat_id, owner_id=user.id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    run_id = await crud.resolve_active_run(session=session, redis=redis, chat=chat)
    if run_id is None:
        return Response(status_code=204)
    # As in create_chat_stream: don't hold a pooled connection while streaming.
    # A run that ends from here on still has its events (RUN_STREAM_TTL_SECONDS):
    # they are replayed up to the end.
    await session.close()
    return StreamingResponse(
        to_ui_message_sse(runs.read_events(redis, run_id)),
        media_type="text/event-stream",
        headers=UI_MESSAGE_STREAM_HEADERS,
    )
