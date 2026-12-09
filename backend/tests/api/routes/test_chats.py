import uuid

from httpx import AsyncClient
from langchain_core.messages import AIMessage, HumanMessage
from redis.asyncio import Redis
from sqlmodel.ext.asyncio.session import AsyncSession

from app import crud
from app.agent.graph import AGENT_NODE, ChatGraph, thread_config
from app.core.config import settings
from app.core.db import seed_messages
from app.core.redis import run_alive_key
from app.models import Chat


async def create_chat(db: AsyncSession) -> Chat:
    chat = Chat(title="Test chat")
    db.add(chat)
    await db.commit()
    await db.refresh(chat)
    return chat


async def start_run(db: AsyncSession, chat: Chat) -> uuid.UUID:
    run_id = uuid.uuid4()
    chat.active_run_id = run_id
    db.add(chat)
    await db.commit()
    return run_id


def url(chat_id: uuid.UUID) -> str:
    return f"{settings.API_V1_STR}/chats/{chat_id}"


async def test_read_chat_not_found(client: AsyncClient) -> None:
    r = await client.get(url(uuid.uuid4()))
    assert r.status_code == 404
    assert r.json() == {"detail": "Chat not found"}


async def test_read_chat_invalid_id(client: AsyncClient) -> None:
    r = await client.get(f"{settings.API_V1_STR}/chats/not-a-uuid")
    assert r.status_code == 422


async def test_read_idle_chat(
    client: AsyncClient, db: AsyncSession, graph: ChatGraph
) -> None:
    chat = await create_chat(db)
    await seed_messages(graph, chat)

    r = await client.get(url(chat.id))

    assert r.status_code == 200
    body = r.json()
    assert body["id"] == str(chat.id)
    assert body["title"] == "Test chat"
    assert body["active_run_id"] is None
    state = (await graph.aget_state(thread_config(chat.id))).values["messages"]
    assert body["messages"] == [
        {
            "id": state[0].id,
            "role": "user",
            "parts": [{"type": "text", "text": "Hi!", "state": "done"}],
        },
        {
            "id": state[1].id,
            "role": "assistant",
            "parts": [
                {"type": "step-start"},
                {"type": "text", "text": "Hello! How can I help?", "state": "done"},
            ],
        },
    ]


async def test_read_chat_without_thread(client: AsyncClient, db: AsyncSession) -> None:
    """A chat whose thread has no checkpoint yet has no messages."""
    chat = await create_chat(db)

    r = await client.get(url(chat.id))

    assert r.status_code == 200
    assert r.json()["messages"] == []


async def test_read_chat_uses_latest_checkpoint(
    client: AsyncClient, db: AsyncSession, graph: ChatGraph
) -> None:
    chat = await create_chat(db)
    await seed_messages(graph, chat)
    await graph.aupdate_state(
        thread_config(chat.id),
        {"messages": [HumanMessage("More?", id="u2"), AIMessage("Sure.", id="a2")]},
        as_node=AGENT_NODE,
    )

    messages = (await client.get(url(chat.id))).json()["messages"]

    assert [m["role"] for m in messages] == ["user", "assistant"] * 2
    assert [m["id"] for m in messages[2:]] == ["u2", "a2"]


async def test_read_chat_with_live_run(
    client: AsyncClient, db: AsyncSession, redis: Redis
) -> None:
    chat = await create_chat(db)
    run_id = await start_run(db, chat)
    await redis.set(run_alive_key(run_id), 1, ex=30)

    r = await client.get(url(chat.id))

    assert r.status_code == 200
    assert r.json()["active_run_id"] == str(run_id)
    await db.refresh(chat)
    assert chat.active_run_id == run_id


async def test_read_chat_with_stale_run_clears_it(
    client: AsyncClient, db: AsyncSession
) -> None:
    chat = await create_chat(db)
    await start_run(db, chat)
    # No heartbeat key in Redis: the worker is gone.

    r = await client.get(url(chat.id))

    assert r.status_code == 200
    assert r.json()["active_run_id"] is None
    await db.refresh(chat)
    assert chat.active_run_id is None


async def test_stale_cleanup_keeps_newer_run(
    client: AsyncClient, db: AsyncSession, redis: Redis
) -> None:
    """A dead run must not release a chat that a newer run has already taken."""
    chat = await create_chat(db)
    old_run_id = await start_run(db, chat)
    new_run_id = await start_run(db, chat)
    await redis.set(run_alive_key(new_run_id), 1, ex=30)

    await crud.clear_stale_run(session=db, chat=chat, run_id=old_run_id)

    await db.refresh(chat)
    assert chat.active_run_id == new_run_id
    assert (await client.get(url(chat.id))).json()["active_run_id"] == str(new_run_id)
