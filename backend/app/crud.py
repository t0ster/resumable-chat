import uuid

from langchain_core.messages import AnyMessage
from redis.asyncio import Redis
from sqlmodel import col, or_, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from app.agent.graph import ChatGraph, thread_config
from app.core.redis import run_alive_key
from app.models import Chat, ChatCursor, PrivateChatCreate, get_datetime_utc


async def get_chat(*, session: AsyncSession, chat_id: uuid.UUID) -> Chat | None:
    return await session.get(Chat, chat_id)


async def create_chat(*, session: AsyncSession, chat_in: PrivateChatCreate) -> Chat:
    chat = Chat(title=chat_in.title)
    if chat_in.updated_at is not None:
        chat.updated_at = chat_in.updated_at
    session.add(chat)
    await session.commit()
    await session.refresh(chat)
    return chat


async def list_chats(
    *, session: AsyncSession, limit: int, cursor: ChatCursor | None = None
) -> tuple[list[Chat], ChatCursor | None]:
    """A page of chats, most recently updated first, and the cursor after it.

    The cursor is None on the last page.
    """
    query = select(Chat).order_by(col(Chat.updated_at).desc(), col(Chat.id).desc())
    if cursor is not None:
        # Rows strictly after the cursor. Expanded rather than a row-value
        # comparison, which SQLite (tests) and the index both handle.
        query = query.where(
            or_(
                col(Chat.updated_at) < cursor.updated_at,
                (col(Chat.updated_at) == cursor.updated_at)
                & (col(Chat.id) < cursor.id),
            )
        )
    # One extra row tells whether another page follows.
    chats = list((await session.exec(query.limit(limit + 1))).all())
    if len(chats) <= limit:
        return chats, None
    chats = chats[:limit]
    return chats, ChatCursor.after(chats[-1])


async def get_chat_messages(
    *, graph: ChatGraph, chat_id: uuid.UUID
) -> list[AnyMessage]:
    """Messages in the latest checkpoint of the chat's thread ([] if it has none)."""
    snapshot = await graph.aget_state(thread_config(chat_id))
    messages: list[AnyMessage] = snapshot.values.get("messages", [])
    return messages


async def clear_stale_run(
    *, session: AsyncSession, chat: Chat, run_id: uuid.UUID
) -> None:
    """Release a chat whose run's worker died."""
    # Conditional: only clear if this run is still the active one, so a run
    # started in the meantime is never released by mistake.
    await session.exec(
        update(Chat)
        .where(col(Chat.id) == chat.id, col(Chat.active_run_id) == run_id)
        .values(active_run_id=None, updated_at=get_datetime_utc())
    )
    await session.commit()
    await session.refresh(chat)


async def resolve_active_run(
    *, session: AsyncSession, redis: Redis, chat: Chat
) -> uuid.UUID | None:
    """Return the chat's run in progress, clearing it first if its worker is gone."""
    run_id = chat.active_run_id
    if run_id is None:
        return None
    if await redis.exists(run_alive_key(run_id)):
        return run_id
    await clear_stale_run(session=session, chat=chat, run_id=run_id)
    return chat.active_run_id
