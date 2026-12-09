import uuid

from langchain_core.messages import AnyMessage
from redis.asyncio import Redis
from sqlmodel import col, update
from sqlmodel.ext.asyncio.session import AsyncSession

from app.agent.graph import ChatGraph, thread_config
from app.core.redis import run_alive_key
from app.models import Chat, get_datetime_utc


async def get_chat(*, session: AsyncSession, chat_id: uuid.UUID) -> Chat | None:
    return await session.get(Chat, chat_id)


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
