from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.routing import APIRoute
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app.agent.graph import build_graph
from app.agent.runs import drain_runs
from app.api.main import api_router
from app.core.config import settings
from app.core.db import engine
from app.core.oauth import OAUTH_STATE_COOKIE, OAUTH_STATE_MAX_AGE
from app.core.redis import redis_client


def custom_generate_unique_id(route: APIRoute) -> str:
    return f"{route.tags[0]}-{route.name}"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    # Checkpoint tables are created by scripts/prestart.sh (checkpointer.setup()).
    async with AsyncConnectionPool(
        settings.PSYCOPG_URI,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=False,
    ) as pool:
        app.state.graph = build_graph(AsyncPostgresSaver(pool))  # type: ignore[arg-type]
        yield
        # Runs need the checkpointer's pool, Redis and the DB engine.
        await drain_runs(settings.RUN_SHUTDOWN_TIMEOUT_SECONDS)
    await redis_client.aclose()
    await engine.dispose()


app = FastAPI(
    lifespan=lifespan,
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    generate_unique_id_function=custom_generate_unique_id,
)

# Set all CORS enabled origins
if settings.all_cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.all_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# Holds Authlib's OAuth state between /oauth/google/login and its callback.
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.SECRET_KEY.get_secret_value(),
    session_cookie=OAUTH_STATE_COOKIE,
    max_age=OAUTH_STATE_MAX_AGE,
    same_site="lax",
    https_only=settings.COOKIE_SECURE,
)

app.include_router(api_router, prefix=settings.API_V1_STR)
