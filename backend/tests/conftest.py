from collections.abc import AsyncGenerator
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import sql
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlmodel.ext.asyncio.session import AsyncSession

from app import crud
from app.agent.graph import ChatGraph, build_graph
from app.api.deps import get_db, get_graph, get_redis, get_session_factory
from app.core.config import settings
from app.main import app
from app.models import User
from tests.fakes import ScriptedChatModel
from tests.helpers import sign_in

# Real Postgres and Redis (dev-infra: `devenv up`), with their own database
# and Redis DB index so tests never touch the dev server's data.
TEST_DB = f"{settings.POSTGRES_DB}_test"
TEST_REDIS_DB = 14
BACKEND_DIR = Path(__file__).resolve().parents[1]


def _with_db(uri: str, db: str) -> str:
    return urlunsplit(urlsplit(uri)._replace(path=f"/{db}"))


SQLALCHEMY_URI = _with_db(str(settings.SQLALCHEMY_DATABASE_URI), TEST_DB)
PSYCOPG_URI = _with_db(settings.PSYCOPG_URI, TEST_DB)
REDIS_URL = _with_db(settings.REDIS_URL, str(TEST_REDIS_DB))
assert urlsplit(settings.REDIS_URL).path != f"/{TEST_REDIS_DB}", (
    "tests would flush the dev Redis DB: change TEST_REDIS_DB"
)

# Every table the app and the checkpointer write to, emptied before each test.
# checkpoint_migrations and alembic_version are left alone: they record
# that the schema is set up.
TABLES = ['"user"', "chat", "checkpoints", "checkpoint_blobs", "checkpoint_writes"]


@pytest.fixture(scope="session", autouse=True)
def _schema() -> None:
    """Recreate the test database once per run, migrated to head."""
    try:
        with psycopg.connect(settings.PSYCOPG_URI, autocommit=True) as conn:
            name = sql.Identifier(TEST_DB)
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name)
            )
            conn.execute(sql.SQL("CREATE DATABASE {}").format(name))
    except psycopg.OperationalError as e:
        pytest.exit(f"Postgres unreachable, start it with `devenv up`: {e}")

    alembic_cfg = Config(BACKEND_DIR / "alembic.ini")
    alembic_cfg.attributes["url"] = SQLALCHEMY_URI
    command.upgrade(alembic_cfg, "head")
    with PostgresSaver.from_conn_string(PSYCOPG_URI) as checkpointer:
        checkpointer.setup()


@pytest.fixture
async def db() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine(SQLALCHEMY_URI)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {', '.join(TABLES)}"))
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def redis() -> AsyncGenerator[Redis, None]:
    client = Redis.from_url(REDIS_URL, decode_responses=True)
    try:
        await client.flushdb()
    except RedisConnectionError as e:
        pytest.exit(f"Redis unreachable, start it with `devenv up redis`: {e}")
    yield client
    await client.aclose()


@pytest.fixture
def model() -> ScriptedChatModel:
    """The graph's LLM: set `replies` (and `gate`) before sending a message."""
    return ScriptedChatModel(replies=[])


@pytest.fixture
async def graph(
    db: AsyncSession,  # noqa: ARG001
    model: ScriptedChatModel,
) -> AsyncGenerator[ChatGraph, None]:
    # Depends on db so its tables are truncated first.
    async with AsyncPostgresSaver.from_conn_string(PSYCOPG_URI) as checkpointer:
        yield build_graph(checkpointer, model)


@pytest.fixture
async def user(db: AsyncSession) -> User:
    """The user `client` is signed in as."""
    return await crud.upsert_google_user(
        session=db, google_sub="google-user", email="user@example.com", full_name="U"
    )


@pytest.fixture
async def other_user(db: AsyncSession) -> User:
    return await crud.upsert_google_user(
        session=db, google_sub="google-other", email="other@example.com", full_name="O"
    )


@pytest.fixture
async def client(
    db: AsyncSession, redis: Redis, graph: ChatGraph, user: User
) -> AsyncGenerator[AsyncClient, None]:
    """The API, signed in as `user` (a minted session cookie; see sign_in)."""
    app.dependency_overrides[get_db] = lambda: db
    # Run workers open their own sessions, on the test database.
    app.dependency_overrides[get_session_factory] = lambda: (
        lambda: AsyncSession(db.bind, expire_on_commit=False)
    )
    app.dependency_overrides[get_redis] = lambda: redis
    app.dependency_overrides[get_graph] = lambda: graph
    # ASGITransport skips the lifespan, which would open the app's own
    # Postgres pool and Redis client on the dev database.
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        sign_in(c, user)
        yield c
    app.dependency_overrides.clear()
