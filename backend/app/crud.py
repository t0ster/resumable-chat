import uuid

from redis import Redis
from sqlmodel import Session, col, select, update

from app.core.redis import run_alive_key
from app.models import Chat, ChatMessage, Run, RunStatus, get_datetime_utc


def get_chat(*, session: Session, chat_id: uuid.UUID) -> Chat | None:
    return session.get(Chat, chat_id)


def list_chat_messages(*, session: Session, chat_id: uuid.UUID) -> list[ChatMessage]:
    statement = (
        select(ChatMessage)
        .where(ChatMessage.chat_id == chat_id)
        .order_by(col(ChatMessage.created_at), col(ChatMessage.id))
    )
    return list(session.exec(statement).all())


def is_run_alive(*, redis: Redis, run_id: uuid.UUID) -> bool:
    return bool(redis.exists(run_alive_key(run_id)))


def fail_stale_run(
    *, session: Session, chat: Chat, run_id: uuid.UUID, reason: str
) -> None:
    """Mark a run whose worker died as failed and release the chat."""
    now = get_datetime_utc()
    run = session.get(Run, run_id)
    if run and run.status == RunStatus.running:
        run.status = RunStatus.error
        run.error = reason
        run.finished_at = now
        session.add(run)

    # Conditional: only clear if this run is still the active one, so a run
    # started in the meantime is never released by mistake.
    session.exec(
        update(Chat)
        .where(col(Chat.id) == chat.id, col(Chat.active_run_id) == run_id)
        .values(active_run_id=None, updated_at=now)
    )
    session.commit()
    session.refresh(chat)


def resolve_active_run(
    *, session: Session, redis: Redis, chat: Chat
) -> uuid.UUID | None:
    """Return the chat's run in progress, clearing it first if its worker is gone."""
    run_id = chat.active_run_id
    if run_id is None:
        return None
    if is_run_alive(redis=redis, run_id=run_id):
        return run_id
    fail_stale_run(
        session=session, chat=chat, run_id=run_id, reason="Run heartbeat expired"
    )
    return chat.active_run_id
