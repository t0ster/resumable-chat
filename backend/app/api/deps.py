from collections.abc import Generator
from typing import Annotated, cast

from fastapi import Depends, Request
from redis import Redis
from sqlmodel import Session

from app.agent.graph import ChatGraph
from app.core.db import engine
from app.core.redis import redis_client


def get_db() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session


def get_redis() -> Redis:
    return redis_client


def get_graph(request: Request) -> ChatGraph:
    # Built in the app lifespan, around the Postgres checkpointer's pool.
    return cast(ChatGraph, request.app.state.graph)


SessionDep = Annotated[Session, Depends(get_db)]
RedisDep = Annotated[Redis, Depends(get_redis)]
GraphDep = Annotated[ChatGraph, Depends(get_graph)]
