from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.postgres import PostgresSaver
from sqlmodel import Session, SQLModel, create_engine, select

from app.agent.graph import AGENT_NODE, ChatGraph, build_graph, thread_config
from app.core.config import settings
from app.models import Chat

engine = create_engine(str(settings.SQLALCHEMY_DATABASE_URI))


# make sure all SQLModel models are imported (app.models) before initializing DB


def init_db(session: Session) -> None:
    # No Alembic yet: create tables directly. Switch to migrations before the
    # schema needs to change on a database with real data.
    SQLModel.metadata.create_all(session.get_bind())

    with PostgresSaver.from_conn_string(settings.PSYCOPG_URI) as checkpointer:
        checkpointer.setup()  # LangGraph's checkpoint tables

        if settings.ENVIRONMENT != "local":
            return
        if session.exec(select(Chat)).first():
            return

        # Seed one demo chat so GET /chats/{id} has something to return.
        chat = Chat(title="Demo chat")
        session.add(chat)
        session.commit()
        seed_messages(build_graph(checkpointer), chat)


def seed_messages(graph: ChatGraph, chat: Chat) -> None:
    # Written as if the agent node produced them, so the thread has nothing pending.
    graph.update_state(
        thread_config(chat.id),
        {
            "messages": [
                HumanMessage("Hi!"),
                AIMessage("Hello! How can I help?"),
            ]
        },
        as_node=AGENT_NODE,
    )
