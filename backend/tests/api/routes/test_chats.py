"""The chats API, as the frontend uses it. Only the LLM is faked."""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from httpx import AsyncClient
from langchain_core.messages import AIMessageChunk
from sqlalchemy import QueuePool
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlmodel.ext.asyncio.session import AsyncSession

from app.agent.ui_stream import ERROR_TEXT
from app.core.security import SESSION_COOKIE
from app.models import Chat, User
from tests.fakes import ScriptedChatModel
from tests.helpers import (
    API,
    DONE,
    create_chat,
    get_chat,
    parse_sse,
    send_message,
    sign_in,
    wait_for_runs,
)

USER_MESSAGE = {"id": "u1", "role": "user", "parts": [{"type": "text", "text": "Hi"}]}


async def test_reply_streams_and_is_saved(
    client: AsyncClient, model: ScriptedChatModel
) -> None:
    model.replies = [
        [
            AIMessageChunk(
                content=[{"type": "reasoning", "reasoning": "Hmm", "index": 0}]
            ),
            AIMessageChunk(content=[{"type": "text", "text": "Hello", "index": 1}]),
            AIMessageChunk(content=[{"type": "text", "text": " there", "index": 1}]),
        ]
    ]
    chat_id = await create_chat(client)

    r = await send_message(client, chat_id)
    await wait_for_runs()

    assert r.status_code == 200
    assert r.headers["x-vercel-ai-ui-message-stream"] == "v1"
    events = parse_sse(r.text)
    message_id = events[0]["messageId"]
    assert events == [
        {"type": "start", "messageId": message_id},
        {"type": "start-step"},
        {"type": "reasoning-start", "id": "0"},
        {"type": "reasoning-delta", "id": "0", "delta": "Hmm"},
        {"type": "reasoning-end", "id": "0"},
        {"type": "text-start", "id": "1"},
        {"type": "text-delta", "id": "1", "delta": "Hello"},
        {"type": "text-delta", "id": "1", "delta": " there"},
        {"type": "text-end", "id": "1"},
        {"type": "finish-step"},
        {"type": "finish", "finishReason": "stop"},
        DONE,
    ]
    # Reloading the chat gives the message useChat built from the stream.
    chat = await get_chat(client, chat_id)
    assert chat["active_run_id"] is None
    assert chat["messages"] == [
        {
            "id": "u1",
            "role": "user",
            "parts": [{"type": "text", "text": "Hi!", "state": "done"}],
        },
        {
            "id": message_id,
            "role": "assistant",
            "parts": [
                {"type": "step-start"},
                {"type": "reasoning", "text": "Hmm", "state": "done"},
                {"type": "text", "text": "Hello there", "state": "done"},
            ],
        },
    ]


async def test_chat_is_released_when_stream_ends(
    client: AsyncClient, model: ScriptedChatModel
) -> None:
    """useChat reloads the chat on finish: the run must be released by then."""
    model.replies = [[AIMessageChunk(content="Hello")]]
    chat_id = await create_chat(client)

    await send_message(client, chat_id)
    # Not waiting for the worker: this is what the client sees on finish.
    chat = await get_chat(client, chat_id)
    await wait_for_runs()

    assert chat["active_run_id"] is None


async def test_run_survives_client_disconnect(
    client: AsyncClient, model: ScriptedChatModel
) -> None:
    model.gate = asyncio.Event()
    model.replies = [[AIMessageChunk(content="Hel"), AIMessageChunk(content="lo")]]
    chat_id = await create_chat(client)

    request = asyncio.create_task(send_message(client, chat_id))
    await model.wait_until_paused()
    chat = await get_chat(client, chat_id)
    assert chat["active_run_id"] is not None
    assert [m["id"] for m in chat["messages"]] == ["u1"]

    request.cancel()  # the client goes away mid-reply
    model.gate.set()
    await wait_for_runs()

    chat = await get_chat(client, chat_id)
    assert chat["active_run_id"] is None
    assert chat["messages"][-1]["parts"][-1]["text"] == "Hello"


async def test_message_during_run_conflicts(
    client: AsyncClient, model: ScriptedChatModel
) -> None:
    model.gate = asyncio.Event()
    model.replies = [[AIMessageChunk(content="Hel"), AIMessageChunk(content="lo")]]
    chat_id = await create_chat(client)
    first = asyncio.create_task(send_message(client, chat_id))
    await model.wait_until_paused()

    r = await send_message(client, chat_id, message_id="u2")

    assert r.status_code == 409
    model.gate.set()
    assert parse_sse((await first).text)[-2:] == [
        {"type": "finish", "finishReason": "stop"},
        DONE,
    ]


async def test_stream_holds_no_db_connection(
    client: AsyncClient, db: AsyncSession, model: ScriptedChatModel
) -> None:
    """A reply can take minutes: it must not hold a pooled connection."""
    model.gate = asyncio.Event()
    model.replies = [[AIMessageChunk(content="Hel"), AIMessageChunk(content="lo")]]
    chat_id = await create_chat(client)
    # The request's session is `db` (conftest), so the route's own handling
    # decides what is checked out: the override is never closed by FastAPI.
    # The graph's checkpointer has its own psycopg pool, not counted here.
    assert isinstance(db.bind, AsyncEngine)
    pool = db.bind.pool
    assert isinstance(pool, QueuePool)
    await db.close()
    assert pool.checkedout() == 0

    request = asyncio.create_task(send_message(client, chat_id))
    await model.wait_until_paused()  # streaming, mid-reply

    assert pool.checkedout() == 0
    model.gate.set()
    assert parse_sse((await request).text)[-2:] == [
        {"type": "finish", "finishReason": "stop"},
        DONE,
    ]


async def test_model_error_ends_stream_and_releases_chat(
    client: AsyncClient, model: ScriptedChatModel
) -> None:
    model.replies = [[AIMessageChunk(content="Hel"), RuntimeError("provider down")]]
    chat_id = await create_chat(client)

    r = await send_message(client, chat_id)
    await wait_for_runs()

    assert parse_sse(r.text)[-2:] == [{"type": "error", "errorText": ERROR_TEXT}, DONE]
    chat = await get_chat(client, chat_id)
    assert chat["active_run_id"] is None
    # The partial reply is not saved.
    assert [m["id"] for m in chat["messages"]] == ["u1"]


async def test_unknown_chat(client: AsyncClient) -> None:
    r = await client.get(f"{API}/chats/{uuid.uuid4()}")
    assert r.status_code == 404


async def test_first_message_creates_chat(
    client: AsyncClient, model: ScriptedChatModel
) -> None:
    """useChat picks the id of a new chat: the first message creates it."""
    model.replies = [[AIMessageChunk(content="Hello")]]
    chat_id = uuid.uuid4()

    r = await send_message(client, chat_id)
    await wait_for_runs()

    assert r.status_code == 200
    chat = await get_chat(client, chat_id)
    assert [m["role"] for m in chat["messages"]] == ["user", "assistant"]


@pytest.mark.parametrize(
    "body",
    [
        {"messages": [USER_MESSAGE]},  # no chat id
        {"id": "not-a-uuid", "messages": [USER_MESSAGE]},
        {"id": str(uuid.uuid4()), "messages": []},
    ],
)
async def test_bad_request_body(client: AsyncClient, body: dict[str, Any]) -> None:
    r = await client.post(f"{API}/chats", json=body)
    assert r.status_code == 422


async def test_rejoin_replays_and_follows_the_run(
    client: AsyncClient, model: ScriptedChatModel
) -> None:
    # The reply: "Hel", then the model waits for the gate, then "lo".
    model.gate = asyncio.Event()
    model.replies = [[AIMessageChunk(content="Hel"), AIMessageChunk(content="lo")]]
    chat_id = uuid.uuid4()  # picked by the client, like useChat does

    # The first message creates the chat and starts the reply; this request
    # streams in the background.
    post = asyncio.create_task(send_message(client, chat_id))
    await model.wait_until_paused()

    # Join mid-reply, then let the reply finish while the rejoin is reading.
    rejoin = asyncio.create_task(client.get(f"{API}/chats/{chat_id}/stream"))
    await asyncio.sleep(0.1)  # time for the rejoin to attach to the run
    model.gate.set()

    r = await rejoin
    assert r.status_code == 200
    assert r.headers["x-vercel-ai-ui-message-stream"] == "v1"
    # The rejoin got the whole reply, the same as the request that started it.
    assert parse_sse(r.text) == parse_sse((await post).text)

    # Once the run has ended, there is nothing to rejoin.
    await wait_for_runs()
    r = await client.get(f"{API}/chats/{chat_id}/stream")
    assert r.status_code == 204


async def test_run_of_dead_worker_is_released(
    client: AsyncClient, db: AsyncSession
) -> None:
    # Arranged in the database: a run whose worker died (no heartbeat).
    chat_id = await create_chat(client)
    chat = await db.get(Chat, chat_id)
    assert chat is not None
    chat.active_run_id = uuid.uuid4()
    db.add(chat)
    await db.commit()

    assert (await get_chat(client, chat_id))["active_run_id"] is None


async def test_list_chats_pages_newest_first(
    client: AsyncClient, db: AsyncSession, user: User
) -> None:
    """updated_at desc, id desc on ties; any page size gives the same order."""
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    us = timedelta(microseconds=1)  # the cursor must keep full precision
    rows = {  # title: (id, updated_at)
        "A": (1, t0),
        "B": (2, t0),
        "C": (3, t0 + us),
        "D": (4, t0 + us),
        "E": (5, t0 + 2 * us),
        "F": (6, t0 - us),
        "G": (7, t0),
    }
    # Arranged in the database: the API cannot set ids.
    db.add_all(
        Chat(title=t, id=uuid.UUID(int=n), updated_at=u, user_id=user.id)
        for t, (n, u) in rows.items()
    )
    await db.commit()

    for limit in (1, 2, 3, 7, 50):
        titles: list[str] = []
        params: dict[str, str | int] = {"limit": limit}
        while True:
            page = (await client.get(f"{API}/chats", params=params)).json()
            titles += [c["title"] for c in page["data"]]
            if page["next_cursor"] is None:
                break
            params["cursor"] = page["next_cursor"]
        assert titles == ["E", "D", "C", "G", "B", "A", "F"]


async def test_chat_routes_need_sign_in(client: AsyncClient) -> None:
    chat_id = await create_chat(client)
    client.cookies.clear()

    for r in [
        await client.get(f"{API}/chats"),
        await client.get(f"{API}/chats/{chat_id}"),
        await client.get(f"{API}/chats/{chat_id}/stream"),
        await send_message(client, chat_id),
    ]:
        assert r.status_code == 401, r.request.url


async def test_chat_routes_reject_invalid_session(client: AsyncClient) -> None:
    client.cookies.set(SESSION_COOKIE, "forged")

    r = await client.get(f"{API}/chats")

    assert r.status_code == 401


async def test_other_users_chat_is_not_found(
    client: AsyncClient, model: ScriptedChatModel, user: User, other_user: User
) -> None:
    model.replies = [[AIMessageChunk(content="Mine")]]
    chat_id = await create_chat(client)
    await send_message(client, chat_id)
    await wait_for_runs()
    sign_in(client, other_user)

    assert (await client.get(f"{API}/chats")).json()["data"] == []
    for r in [
        await client.get(f"{API}/chats/{chat_id}"),
        await client.get(f"{API}/chats/{chat_id}/stream"),
        await send_message(client, chat_id, text="Let me in"),
    ]:
        assert r.status_code == 404, r.request.url
    # The rejected message never reached the owner's chat.
    sign_in(client, user)
    chat = await get_chat(client, chat_id)
    assert [m["role"] for m in chat["messages"]] == ["user", "assistant"]


async def test_list_chats_only_own(
    client: AsyncClient, user: User, other_user: User
) -> None:
    sign_in(client, other_user)
    await create_chat(client, title="Theirs")
    sign_in(client, user)
    mine = await create_chat(client, title="Mine")

    page = (await client.get(f"{API}/chats")).json()

    assert [c["id"] for c in page["data"]] == [str(mine)]
