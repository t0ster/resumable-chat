import uuid

from langchain_core.messages import AnyMessage
from redis.asyncio import Redis
from sqlalchemy import tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from app.agent.graph import ChatGraph, thread_config
from app.core.redis import run_alive_key
from app.models import Chat, ChatCursor, PrivateChatCreate, User, get_datetime_utc


async def get_user(*, session: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await session.get(User, user_id)


async def upsert_google_user(
    *, session: AsyncSession, google_sub: str, email: str, full_name: str | None
) -> User:
    """The user with this Google `sub`, created on first sign-in; email and
    name are refreshed every time. Safe under concurrent sign-ins."""
    result = await session.exec(
        insert(User)
        .values(google_sub=google_sub, email=email, full_name=full_name)
        .on_conflict_do_update(
            index_elements=["google_sub"],
            set_={"email": email, "full_name": full_name},
        )
        .returning(col(User.id))
    )
    user_id: uuid.UUID = result.scalar_one()
    await session.commit()
    user = await session.get(User, user_id, populate_existing=True)
    assert user is not None
    return user


async def get_chat(
    *, session: AsyncSession, chat_id: uuid.UUID, owner_id: uuid.UUID
) -> Chat | None:
    """The chat, or None if it doesn't exist or belongs to someone else."""
    chat = await session.get(Chat, chat_id)
    return chat if chat is not None and chat.user_id == owner_id else None


async def get_or_create_chat(
    *, session: AsyncSession, chat_id: uuid.UUID, owner_id: uuid.UUID
) -> Chat | None:
    """The chat, created (untitled, owned by owner_id) if missing; None if
    the id is taken by another user's chat. Safe under concurrent calls."""
    await session.exec(
        insert(Chat)
        .values(id=chat_id, user_id=owner_id)
        .on_conflict_do_nothing(index_elements=["id"])
    )
    await session.commit()
    # The row may predate this call: check whose it is.
    return await get_chat(session=session, chat_id=chat_id, owner_id=owner_id)


async def create_chat(
    *, session: AsyncSession, chat_in: PrivateChatCreate, owner_id: uuid.UUID
) -> Chat:
    chat = Chat(title=chat_in.title, user_id=owner_id)
    if chat_in.updated_at is not None:
        chat.updated_at = chat_in.updated_at
    session.add(chat)
    await session.commit()
    await session.refresh(chat)
    return chat


async def list_chats(
    *,
    session: AsyncSession,
    owner_id: uuid.UUID,
    limit: int,
    cursor: ChatCursor | None = None,
) -> tuple[list[Chat], ChatCursor | None]:
    """A page of the user's chats, most recently updated first, and the
    cursor after it.

    The cursor is None on the last page.
    """
    query = (
        select(Chat)
        .where(col(Chat.user_id) == owner_id)
        .order_by(col(Chat.updated_at).desc(), col(Chat.id).desc())
    )
    if cursor is not None:
        # Rows strictly after the cursor: a row-value comparison, which
        # Postgres answers from the (updated_at, id) index.
        query = query.where(
            tuple_(col(Chat.updated_at), col(Chat.id))
            < tuple_(cursor.updated_at, cursor.id)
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


async def claim_run(*, session: AsyncSession, chat: Chat, run_id: uuid.UUID) -> bool:
    """Make run_id the chat's active run, unless another run holds it.

    Also bumps updated_at: a chat with a new message moves to the top of the
    list.
    """
    # Conditional, so of two concurrent requests only one wins.
    result = await session.exec(
        update(Chat)
        .where(col(Chat.id) == chat.id, col(Chat.active_run_id).is_(None))
        .values(active_run_id=run_id, updated_at=get_datetime_utc())
    )
    await session.commit()
    await session.refresh(chat)
    return result.rowcount == 1


async def release_run(
    *, session: AsyncSession, chat_id: uuid.UUID, run_id: uuid.UUID
) -> None:
    """Clear the chat's active run, if it is still run_id."""
    # Conditional: only clear if this run is still the active one, so a run
    # started in the meantime is never released by mistake.
    await session.exec(
        update(Chat)
        .where(col(Chat.id) == chat_id, col(Chat.active_run_id) == run_id)
        .values(active_run_id=None, updated_at=get_datetime_utc())
    )
    await session.commit()


async def clear_stale_run(
    *, session: AsyncSession, chat: Chat, run_id: uuid.UUID
) -> None:
    """Release a chat whose run's worker died."""
    await release_run(session=session, chat_id=chat.id, run_id=run_id)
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
