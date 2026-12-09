import base64
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from redis.asyncio import Redis
from sqlmodel.ext.asyncio.session import AsyncSession

from app import crud
from app.agent.graph import AGENT_NODE, ChatGraph, thread_config
from app.core.config import settings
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


async def add_messages(graph: ChatGraph, chat: Chat, *messages: AnyMessage) -> None:
    """Write messages to the chat's thread as if the agent node produced them."""
    await graph.aupdate_state(
        thread_config(chat.id), {"messages": list(messages)}, as_node=AGENT_NODE
    )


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
    await add_messages(
        graph, chat, HumanMessage("Hi!", id="u1"), AIMessage("Hello!", id="a1")
    )

    r = await client.get(url(chat.id))

    assert r.status_code == 200
    body = r.json()
    assert body["id"] == str(chat.id)
    assert body["title"] == "Test chat"
    assert body["active_run_id"] is None
    # Conversion itself is covered in tests/agent/test_ui_messages.py.
    assert [(m["id"], m["role"]) for m in body["messages"]] == [
        ("u1", "user"),
        ("a1", "assistant"),
    ]


async def test_read_chat_without_thread(client: AsyncClient, db: AsyncSession) -> None:
    """A chat whose thread has no checkpoint yet has no messages."""
    chat = await create_chat(db)

    r = await client.get(url(chat.id))

    assert r.status_code == 200
    assert r.json()["messages"] == []


async def test_read_chat_with_live_run(
    client: AsyncClient, db: AsyncSession, redis: Redis
) -> None:
    chat = await create_chat(db)
    run_id = await start_run(db, chat)
    await redis.set(run_alive_key(run_id), 1, ex=30)

    r = await client.get(url(chat.id))

    assert r.status_code == 200
    assert r.json()["active_run_id"] == str(run_id)


async def test_read_chat_with_stale_run_clears_it(
    client: AsyncClient, db: AsyncSession
) -> None:
    chat = await create_chat(db)
    await start_run(db, chat)
    # No heartbeat key in Redis: the worker is gone.

    r = await client.get(url(chat.id))

    assert r.status_code == 200
    assert r.json()["active_run_id"] is None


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


# GET /chats


LIST_URL = f"{settings.API_V1_STR}/chats"
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


async def add_chats(db: AsyncSession, *updated_at: datetime) -> list[Chat]:
    chats = [Chat(title=f"Chat {i}", updated_at=u) for i, u in enumerate(updated_at)]
    db.add_all(chats)
    await db.commit()
    return chats


async def fetch_titles(client: AsyncClient, limit: int) -> list[str]:
    """Follow next_cursor to the end. Every page but the last must be full,
    and the last one non-empty (no trailing empty page)."""
    titles: list[str] = []
    params: dict[str, str | int] = {"limit": limit}
    while True:
        body = (await client.get(LIST_URL, params=params)).json()
        titles += [c["title"] for c in body["data"]]
        if body["next_cursor"] is None:
            assert 0 < len(body["data"]) <= limit
            return titles
        assert len(body["data"]) == limit
        params["cursor"] = body["next_cursor"]


async def test_list_chats_empty(client: AsyncClient) -> None:
    r = await client.get(LIST_URL)
    assert r.json() == {"data": [], "next_cursor": None}


async def test_list_chats_paging(client: AsyncClient, db: AsyncSession) -> None:
    """updated_at desc, id desc on ties; any page size gives the same order."""
    us = timedelta(microseconds=1)  # the cursor must keep full precision
    rows = {  # title: (id, updated_at)
        "A": (1, T0),
        "B": (2, T0),
        "C": (3, T0 + us),
        "D": (4, T0 + us),
        "E": (5, T0 + 2 * us),
        "F": (6, T0 - us),
        "G": (7, T0),
    }
    db.add_all(
        Chat(title=t, id=uuid.UUID(int=n), updated_at=u) for t, (n, u) in rows.items()
    )
    await db.commit()

    for limit in (1, 2, 3, 7, 50):
        assert await fetch_titles(client, limit) == ["E", "D", "C", "G", "B", "A", "F"]


async def test_list_chats_default_limit(client: AsyncClient, db: AsyncSession) -> None:
    await add_chats(db, *(T0 + timedelta(seconds=i) for i in range(51)))
    body = (await client.get(LIST_URL)).json()
    assert len(body["data"]) == 50
    assert body["next_cursor"] is not None


def b64(raw: str) -> str:
    return base64.urlsafe_b64encode(raw.encode()).decode()


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"cursor": "not base64!"},
        {"cursor": b64('{"updated_at": "x", "id": "y"}')},
        # A naive timestamp is ambiguous.
        {
            "cursor": b64(
                f'{{"updated_at": "2026-01-01T00:00:00", "id": "{uuid.uuid4()}"}}'
            )
        },
    ],
)
async def test_list_chats_invalid_params(
    client: AsyncClient, params: dict[str, str | int]
) -> None:
    r = await client.get(LIST_URL, params=params)
    assert r.status_code == 422
