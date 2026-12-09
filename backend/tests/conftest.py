from collections.abc import AsyncGenerator

import pytest
from fakeredis import FakeAsyncRedis
from httpx import ASGITransport, AsyncClient
from langgraph.checkpoint.memory import InMemorySaver
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from app.agent.graph import ChatGraph, build_graph
from app.api.deps import get_db, get_graph, get_redis
from app.main import app


@pytest.fixture
async def db() -> AsyncGenerator[AsyncSession, None]:
    # In-memory SQLite, so the tests need neither Postgres nor Redis running.
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session
    await engine.dispose()


@pytest.fixture
def redis() -> Redis:
    return FakeAsyncRedis(decode_responses=True)


@pytest.fixture
def graph() -> ChatGraph:
    # In-memory checkpointer in place of Postgres.
    return build_graph(InMemorySaver())


@pytest.fixture
async def client(
    db: AsyncSession, redis: Redis, graph: ChatGraph
) -> AsyncGenerator[AsyncClient, None]:
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_redis] = lambda: redis
    app.dependency_overrides[get_graph] = lambda: graph
    # ASGITransport skips the lifespan, which would open the Postgres pool.
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    app.dependency_overrides.clear()
