from collections.abc import AsyncGenerator
from typing import Annotated, cast

from fastapi import Depends, Request
from redis.asyncio import Redis
from sqlmodel.ext.asyncio.session import AsyncSession

from app.agent.graph import ChatGraph
from app.core.db import engine
from app.core.redis import redis_client


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session


def get_redis() -> Redis:
    return redis_client


def get_graph(request: Request) -> ChatGraph:
    # Built in the app lifespan, around the Postgres checkpointer's pool.
    return cast(ChatGraph, request.app.state.graph)


SessionDep = Annotated[AsyncSession, Depends(get_db)]
RedisDep = Annotated[Redis, Depends(get_redis)]
GraphDep = Annotated[ChatGraph, Depends(get_graph)]
