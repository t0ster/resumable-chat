from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings

engine = create_async_engine(str(settings.SQLALCHEMY_DATABASE_URI))


async def init_db() -> None:
    # The app's tables come from Alembic (`alembic upgrade head` in
    # scripts/prestart.sh); LangGraph manages its own.
    async with AsyncPostgresSaver.from_conn_string(
        settings.PSYCOPG_URI
    ) as checkpointer:
        await checkpointer.setup()  # LangGraph's checkpoint tables
