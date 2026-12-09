from datetime import datetime, timezone

from httpx import AsyncClient

from app.core.config import settings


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
