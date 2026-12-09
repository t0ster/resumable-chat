from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy.ext.asyncio import create_async_engine
from sqlmodel import SQLModel

# Registers the tables on SQLModel.metadata for create_all below.
import app.models  # noqa: F401 # pyright: ignore[reportUnusedImport]
from app.core.config import settings

engine = create_async_engine(str(settings.SQLALCHEMY_DATABASE_URI))


async def init_db() -> None:
    # No Alembic yet: create tables directly. Switch to migrations before the
    # schema needs to change on a database with real data.
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)

    async with AsyncPostgresSaver.from_conn_string(
        settings.PSYCOPG_URI
    ) as checkpointer:
        await checkpointer.setup()  # LangGraph's checkpoint tables
