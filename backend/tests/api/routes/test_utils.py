from httpx import AsyncClient

from app.core.config import settings


async def test_hello(client: AsyncClient) -> None:
    r = await client.get(f"{settings.API_V1_STR}/utils/hello/")

    assert r.status_code == 200
    assert r.json() == {"message": "Hello, world!"}
