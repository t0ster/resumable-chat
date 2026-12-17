import uuid
from collections.abc import AsyncGenerator, Callable
from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyCookie
from redis.asyncio import Redis
from sqlmodel.ext.asyncio.session import AsyncSession

from app import crud
from app.agent.graph import ChatGraph
from app.core.db import engine
from app.core.redis import redis_client
from app.core.security import SESSION_COOKIE, decode_access_token
from app.models import User


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session


SessionFactory = Callable[[], AsyncSession]


def get_session_factory() -> SessionFactory:
    """For work that outlives the request (run workers)."""
    return lambda: AsyncSession(engine, expire_on_commit=False)


def get_redis() -> Redis:
    return redis_client


def get_graph(request: Request) -> ChatGraph:
    # Built in the app lifespan, around the Postgres checkpointer's pool.
    return cast(ChatGraph, request.app.state.graph)


SessionDep = Annotated[AsyncSession, Depends(get_db)]
RedisDep = Annotated[Redis, Depends(get_redis)]
GraphDep = Annotated[ChatGraph, Depends(get_graph)]
SessionFactoryDep = Annotated[SessionFactory, Depends(get_session_factory)]


# The session JWT set by the Google callback. auto_error=False: we answer
# 401 ourselves, for a missing cookie as for a bad one. (Bearer tokens later.)
session_cookie = APIKeyCookie(name=SESSION_COOKIE, auto_error=False)


async def get_current_user(
    session: SessionDep, token: Annotated[str | None, Depends(session_cookie)]
) -> User:
    user_id: uuid.UUID | None = decode_access_token(token) if token else None
    user = await crud.get_user(session=session, user_id=user_id) if user_id else None
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
