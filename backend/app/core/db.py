from sqlmodel import Session, SQLModel, create_engine, select

from app.core.config import settings
from app.models import Chat, ChatMessage, MessageRole

engine = create_engine(str(settings.SQLALCHEMY_DATABASE_URI))


# make sure all SQLModel models are imported (app.models) before initializing DB


def init_db(session: Session) -> None:
    # No Alembic yet: create tables directly. Switch to migrations before the
    # schema needs to change on a database with real data.
    SQLModel.metadata.create_all(session.get_bind())

    if settings.ENVIRONMENT != "local":
        return

    # Seed one demo chat so GET /chats/{id} has something to return.
    if session.exec(select(Chat)).first():
        return
    chat = Chat(title="Demo chat")
    session.add(chat)
    session.flush()
    session.add(
        ChatMessage(
            chat_id=chat.id,
            role=MessageRole.user,
            parts=[{"type": "text", "text": "Hi!"}],
        )
    )
    session.add(
        ChatMessage(
            chat_id=chat.id,
            role=MessageRole.assistant,
            parts=[{"type": "text", "text": "Hello! How can I help?"}],
        )
    )
    session.commit()
