"""Shared test helpers: drive the API the way the frontend does."""

import asyncio
import json
import uuid
from collections.abc import Callable
from typing import Any

from httpx import AsyncClient, Response

from app.agent import runs
from app.core.config import settings

API = settings.API_V1_STR
DONE = "[DONE]"


async def create_chat(client: AsyncClient, **fields: Any) -> uuid.UUID:
    """Create a chat through the dev-only endpoint (as the e2e tests do)."""
    r = await client.post(f"{API}/private/chats", json={"title": "Test chat", **fields})
    assert r.status_code == 200
    return uuid.UUID(r.json()["id"])


async def get_chat(client: AsyncClient, chat_id: uuid.UUID) -> dict[str, Any]:
    r = await client.get(f"{API}/chats/{chat_id}")
    assert r.status_code == 200
    result: dict[str, Any] = r.json()
    return result


async def send_message(
    client: AsyncClient,
    chat_id: uuid.UUID,
    text: str = "Hi!",
    message_id: str = "u1",
    trigger: str = "submit-message",
) -> Response:
    """POST what useChat's default transport sends; returns the whole stream."""
    return await client.post(
        f"{API}/chats/{chat_id}/runs/stream",
        json={
            "id": str(chat_id),
            "trigger": trigger,
            "messageId": None,
            "messages": [
                {
                    "id": message_id,
                    "role": "user",
                    "parts": [{"type": "text", "text": text}],
                }
            ],
        },
    )


def parse_sse(text: str) -> list[Any]:
    """The UI message stream's parts, then [DONE]."""
    events: list[Any] = []
    for block in text.strip().split("\n\n"):
        assert block.startswith("data: ")
        data = block[len("data: ") :]
        events.append(data if data == DONE else json.loads(data))
    return events


async def wait_for_runs() -> None:
    """Wait for every background run to finish."""
    await asyncio.wait_for(asyncio.gather(*runs.RUN_TASKS), timeout=5)


async def wait_until(condition: Callable[[], bool]) -> None:
    async def poll() -> None:
        while not condition():
            await asyncio.sleep(0.01)

    await asyncio.wait_for(poll(), timeout=5)
