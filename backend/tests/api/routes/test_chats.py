import base64
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from langchain_core.messages import AIMessage, HumanMessage
from redis.asyncio import Redis
from sqlmodel.ext.asyncio.session import AsyncSession

from app import crud
from app.agent.graph import AGENT_NODE, ChatGraph, thread_config
from app.core.config import settings
from app.core.db import seed_messages
from app.core.redis import run_alive_key
from app.models import Chat, ChatCursor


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


# GET /chats


LIST_URL = f"{settings.API_V1_STR}/chats"


async def add_chats(db: AsyncSession, *updated_at: datetime) -> list[Chat]:
    chats = [Chat(title=f"Chat {i}", updated_at=u) for i, u in enumerate(updated_at)]
    db.add_all(chats)
    await db.commit()
    return chats


def expected_order(chats: list[Chat]) -> list[str]:
    """Ids in the list order: updated_at desc, then id desc."""
    ordered = sorted(chats, key=lambda c: (c.updated_at, c.id), reverse=True)
    return [str(c.id) for c in ordered]


async def fetch_all(client: AsyncClient, limit: int) -> tuple[list[str], int]:
    """Follow next_cursor to the end; returns the ids and the number of pages."""
    ids: list[str] = []
    pages = 0
    cursor: str | None = None
    while True:
        params: dict[str, str | int] = {"limit": limit}
        if cursor is not None:
            params["cursor"] = cursor
        r = await client.get(LIST_URL, params=params)
        assert r.status_code == 200
        body = r.json()
        pages += 1
        assert len(body["data"]) <= limit
        ids += [c["id"] for c in body["data"]]
        cursor = body["next_cursor"]
        if cursor is None:
            return ids, pages


T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


async def test_list_chats_empty(client: AsyncClient) -> None:
    r = await client.get(LIST_URL)
    assert r.status_code == 200
    assert r.json() == {"data": [], "next_cursor": None}


async def test_list_chats_fields_and_order(
    client: AsyncClient, db: AsyncSession
) -> None:
    chats = await add_chats(db, T0, T0 + timedelta(hours=2), T0 + timedelta(hours=1))

    r = await client.get(LIST_URL)

    assert r.status_code == 200
    body = r.json()
    assert body["next_cursor"] is None
    assert [c["title"] for c in body["data"]] == ["Chat 1", "Chat 2", "Chat 0"]
    assert set(body["data"][0]) == {"id", "title", "created_at", "updated_at"}
    assert body["data"][0]["id"] == str(chats[1].id)


async def test_list_chats_pages_without_gaps_or_duplicates(
    client: AsyncClient, db: AsyncSession
) -> None:
    chats = await add_chats(db, *(T0 + timedelta(minutes=i) for i in range(7)))

    ids, pages = await fetch_all(client, limit=3)

    assert pages == 3
    assert ids == expected_order(chats)


async def test_list_chats_ties_on_updated_at(
    client: AsyncClient, db: AsyncSession
) -> None:
    """Chats sharing updated_at are ordered by id, and paging splits them cleanly."""
    chats = await add_chats(db, *([T0] * 5), *([T0 + timedelta(seconds=1)] * 2))

    for limit in (1, 2, 3):
        ids, _ = await fetch_all(client, limit=limit)
        assert ids == expected_order(chats)


async def test_list_chats_exact_page_has_no_next(
    client: AsyncClient, db: AsyncSession
) -> None:
    await add_chats(db, T0, T0 + timedelta(minutes=1))

    r = await client.get(LIST_URL, params={"limit": 2})

    assert len(r.json()["data"]) == 2
    assert r.json()["next_cursor"] is None


async def test_list_chats_cursor_round_trip(
    client: AsyncClient, db: AsyncSession
) -> None:
    chats = await add_chats(db, T0, T0 + timedelta(microseconds=1))

    first = (await client.get(LIST_URL, params={"limit": 1})).json()
    cursor = ChatCursor.decode(first["next_cursor"])

    assert cursor == ChatCursor(
        updated_at=T0 + timedelta(microseconds=1), id=chats[1].id
    )
    second = await client.get(
        LIST_URL, params={"limit": 1, "cursor": first["next_cursor"]}
    )
    assert [c["id"] for c in second.json()["data"]] == [str(chats[0].id)]


@pytest.mark.parametrize(
    "cursor",
    [
        "not base64!",
        "abc",
        base64.urlsafe_b64encode(b"not json").decode(),
        base64.urlsafe_b64encode(b'{"updated_at": "x", "id": "y"}').decode(),
        # A naive timestamp is ambiguous.
        base64.urlsafe_b64encode(
            json.dumps(
                {"updated_at": "2026-01-01T00:00:00", "id": str(uuid.uuid4())}
            ).encode()
        ).decode(),
    ],
)
async def test_list_chats_malformed_cursor(client: AsyncClient, cursor: str) -> None:
    r = await client.get(LIST_URL, params={"cursor": cursor})
    assert r.status_code == 422
    assert r.json() == {"detail": "Invalid cursor"}


@pytest.mark.parametrize(
    ("limit", "status"), [(0, 422), (1, 200), (100, 200), (101, 422)]
)
async def test_list_chats_limit_bounds(
    client: AsyncClient, limit: int, status: int
) -> None:
    r = await client.get(LIST_URL, params={"limit": limit})
    assert r.status_code == status


async def test_list_chats_default_limit(client: AsyncClient, db: AsyncSession) -> None:
    await add_chats(db, *(T0 + timedelta(seconds=i) for i in range(51)))

    body = (await client.get(LIST_URL)).json()

    assert len(body["data"]) == 50
    assert body["next_cursor"] is not None
