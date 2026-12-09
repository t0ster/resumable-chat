from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy.ext.asyncio import create_async_engine
from sqlmodel import SQLModel

from app.agent.graph import AGENT_NODE, ChatGraph, thread_config
from app.core.config import settings
from app.models import Chat

engine = create_async_engine(str(settings.SQLALCHEMY_DATABASE_URI))


async def init_db() -> None:
    # No Alembic yet: create tables directly. Switch to migrations before the
    # schema needs to change on a database with real data. Importing
    # app.models (above) is what registers the tables on SQLModel.metadata.
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)

    async with AsyncPostgresSaver.from_conn_string(
        settings.PSYCOPG_URI
    ) as checkpointer:
        await checkpointer.setup()  # LangGraph's checkpoint tables


async def seed_messages(graph: ChatGraph, chat: Chat) -> None:
    """Give a chat a short demo exchange (not run automatically; tests use it)."""
    # Written as if the agent node produced them, so the thread has nothing pending.
    await graph.aupdate_state(
        thread_config(chat.id),
        {
            "messages": [
                HumanMessage("Hi!"),
                AIMessage("Hello! How can I help?"),
            ]
        },
        as_node=AGENT_NODE,
    )
