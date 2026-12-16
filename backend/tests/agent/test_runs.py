"""Run workers across a backend shutdown."""

import asyncio

import pytest
from httpx import AsyncClient
from langchain_core.messages import AIMessageChunk

from app.core.config import settings
from app.main import app
from tests.conftest import TEST_DB
from tests.fakes import ScriptedChatModel
from tests.helpers import (
    DONE,
    create_chat,
    get_chat,
    parse_sse,
    send_message,
)


async def test_shutdown_lets_running_reply_finish(
    client: AsyncClient, model: ScriptedChatModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The app's real lifespan, its checkpointer pool on the test database.
    # Requests still use the test graph, Redis and sessions (conftest).
    monkeypatch.setattr(settings, "POSTGRES_DB", TEST_DB)
    monkeypatch.setattr(settings, "RUN_SHUTDOWN_TIMEOUT_SECONDS", 5)
    model.gate = asyncio.Event()
    model.replies = [[AIMessageChunk(content="Hel"), AIMessageChunk(content="lo")]]
    lifespan = app.router.lifespan_context(app)
    await lifespan.__aenter__()
    chat_id = await create_chat(client)
    request = asyncio.create_task(send_message(client, chat_id))
    await model.wait_until_paused()

    shutdown = asyncio.create_task(lifespan.__aexit__(None, None, None))
    await asyncio.sleep(0.2)
    assert not shutdown.done()  # waiting for the reply
    model.gate.set()
    await asyncio.wait_for(shutdown, timeout=5)

    assert parse_sse((await request).text)[-2:] == [
        {"type": "finish", "finishReason": "stop"},
        DONE,
    ]
    chat = await get_chat(client, chat_id)
    assert chat["active_run_id"] is None
    assert chat["messages"][-1]["parts"][-1]["text"] == "Hello"
