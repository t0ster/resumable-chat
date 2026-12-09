from datetime import datetime, timezone

from httpx import AsyncClient

from app.core.config import settings

URL = f"{settings.API_V1_STR}/private/chats"


async def test_create_chat(client: AsyncClient) -> None:
    r = await client.post(URL, json={"title": "E2E chat"})

    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "E2E chat"
    listed = (await client.get(f"{settings.API_V1_STR}/chats")).json()["data"]
    assert [c["id"] for c in listed] == [body["id"]]


async def test_create_chat_with_updated_at(client: AsyncClient) -> None:
    updated_at = datetime(2000, 1, 2, 3, 4, 5, tzinfo=timezone.utc)

    r = await client.post(
        URL, json={"title": None, "updated_at": updated_at.isoformat()}
    )

    assert r.status_code == 200
    assert r.json()["title"] is None
    # SQLite drops the timezone on the way back.
    assert r.json()["updated_at"].removesuffix("Z").startswith("2000-01-02T03:04:05")
