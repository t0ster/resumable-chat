from collections.abc import Generator

import fakeredis
import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.api.deps import get_db, get_redis
from app.main import app


@pytest.fixture
def db() -> Generator[Session, None, None]:
    # In-memory SQLite, so the tests need neither Postgres nor Redis running.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def redis() -> Redis:
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def client(db: Session, redis: Redis) -> Generator[TestClient, None, None]:
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_redis] = lambda: redis
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
