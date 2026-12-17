import asyncio
from datetime import datetime, timezone

from httpx import AsyncClient
from langchain_core.messages import AIMessageChunk

from app.agent.ui_stream import INTERRUPTED_TEXT
from app.core.config import settings
from app.core.security import SESSION_COOKIE
from tests.fakes import ScriptedChatModel
from tests.helpers import (
    DONE,
    create_chat,
    get_chat,
    parse_sse,
    send_message,
)


async def test_create_chat(client: AsyncClient) -> None:
    updated_at = datetime(2000, 1, 2, tzinfo=timezone.utc)

    r = await client.post(
        f"{settings.API_V1_STR}/private/chats",
        json={"title": "E2E chat", "updated_at": updated_at.isoformat()},
    )

    assert r.status_code == 200
    chat = r.json()
    assert datetime.fromisoformat(chat["updated_at"]) == updated_at
    assert (await client.get(f"{settings.API_V1_STR}/chats")).json()["data"] == [chat]


async def test_interrupt_run(client: AsyncClient, model: ScriptedChatModel) -> None:
    model.gate = asyncio.Event()
    model.replies = [[AIMessageChunk(content="Hel"), AIMessageChunk(content="lo")]]
    chat_id = await create_chat(client)
    url = f"{settings.API_V1_STR}/private/chats/{chat_id}/run/interrupt"
    assert (await client.post(url)).status_code == 404
    request = asyncio.create_task(send_message(client, chat_id))
    await model.wait_until_paused()

    r = await client.post(url)

    assert r.status_code == 204
    assert parse_sse((await request).text)[-2:] == [
        {"type": "error", "errorText": INTERRUPTED_TEXT},
        DONE,
    ]
    assert (await get_chat(client, chat_id))["active_run_id"] is None


async def test_login_signs_in_as_test_user(client: AsyncClient) -> None:
    client.cookies.clear()
    await create_chat_as_other(client)

    r = await client.post(
        f"{settings.API_V1_STR}/private/login", json={"email": "e2e@example.com"}
    )

    assert r.status_code == 200
    assert r.json()["email"] == "e2e@example.com"
    assert SESSION_COOKIE in r.cookies
    # Signed in as that user: their (empty) chat list, not the other's.
    chats = await client.get(f"{settings.API_V1_STR}/chats")
    assert chats.status_code == 200
    assert chats.json()["data"] == []
    # The same email signs in as the same user.
    again = await client.post(
        f"{settings.API_V1_STR}/private/login", json={"email": "e2e@example.com"}
    )
    assert again.json()["id"] == r.json()["id"]


async def create_chat_as_other(client: AsyncClient) -> None:
    await client.post(
        f"{settings.API_V1_STR}/private/login", json={"email": "other@example.com"}
    )
    await create_chat(client)
    client.cookies.clear()
