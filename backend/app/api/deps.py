from collections.abc import Generator
from typing import Annotated

from fastapi import Depends
from redis import Redis
from sqlmodel import Session

from app.core.db import engine
from app.core.redis import redis_client


def get_db() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session


def get_redis() -> Redis:
    return redis_client


SessionDep = Annotated[Session, Depends(get_db)]
RedisDep = Annotated[Redis, Depends(get_redis)]
