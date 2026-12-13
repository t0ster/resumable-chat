import asyncio
from datetime import datetime, timezone

from httpx import AsyncClient
from langchain_core.messages import AIMessageChunk

from app.agent.ui_stream import INTERRUPTED_TEXT
from app.core.config import settings
from tests.fakes import ScriptedChatModel
from tests.helpers import (
    DONE,
    create_chat,
    get_chat,
    parse_sse,
    send_message,
    wait_until,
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
    await wait_until(lambda: bool(model.calls))

    r = await client.post(url)

    assert r.status_code == 204
    assert parse_sse((await request).text)[-2:] == [
        {"type": "error", "errorText": INTERRUPTED_TEXT},
        DONE,
    ]
    assert (await get_chat(client, chat_id))["active_run_id"] is None
