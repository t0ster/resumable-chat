import uuid

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from redis import Redis
from sqlmodel import Session

from app.agent.graph import AGENT_NODE, ChatGraph, thread_config
from app.core.config import settings
from app.core.db import seed_messages
from app.core.redis import run_alive_key
from app.models import Chat, Run, RunStatus


def create_chat(db: Session) -> Chat:
    chat = Chat(title="Test chat")
    db.add(chat)
    db.commit()
    db.refresh(chat)
    return chat


def start_run(db: Session, chat: Chat) -> Run:
    run = Run(chat_id=chat.id)
    db.add(run)
    chat.active_run_id = run.id
    db.add(chat)
    db.commit()
    db.refresh(run)
    return run


def url(chat_id: uuid.UUID) -> str:
    return f"{settings.API_V1_STR}/chats/{chat_id}"


def test_read_chat_not_found(client: TestClient) -> None:
    r = client.get(url(uuid.uuid4()))
    assert r.status_code == 404
    assert r.json() == {"detail": "Chat not found"}


def test_read_chat_invalid_id(client: TestClient) -> None:
    r = client.get(f"{settings.API_V1_STR}/chats/not-a-uuid")
    assert r.status_code == 422


def test_read_idle_chat(client: TestClient, db: Session, graph: ChatGraph) -> None:
    chat = create_chat(db)
    seed_messages(graph, chat)

    r = client.get(url(chat.id))

    assert r.status_code == 200
    body = r.json()
    assert body["id"] == str(chat.id)
    assert body["title"] == "Test chat"
    assert body["active_run_id"] is None
    state = graph.get_state(thread_config(chat.id)).values["messages"]
    assert body["messages"] == [
        {
            "id": state[0].id,
            "role": "user",
            "parts": [{"type": "text", "text": "Hi!", "state": "done"}],
        },
        {
            "id": state[1].id,
            "role": "assistant",
            "parts": [
                {"type": "step-start"},
                {"type": "text", "text": "Hello! How can I help?", "state": "done"},
            ],
        },
    ]


def test_read_chat_without_thread(client: TestClient, db: Session) -> None:
    """A chat whose thread has no checkpoint yet has no messages."""
    chat = create_chat(db)

    r = client.get(url(chat.id))

    assert r.status_code == 200
    assert r.json()["messages"] == []


def test_read_chat_uses_latest_checkpoint(
    client: TestClient, db: Session, graph: ChatGraph
) -> None:
    chat = create_chat(db)
    seed_messages(graph, chat)
    graph.update_state(
        thread_config(chat.id),
        {"messages": [HumanMessage("More?", id="u2"), AIMessage("Sure.", id="a2")]},
        as_node=AGENT_NODE,
    )

    messages = client.get(url(chat.id)).json()["messages"]

    assert [m["role"] for m in messages] == ["user", "assistant"] * 2
    assert [m["id"] for m in messages[2:]] == ["u2", "a2"]


def test_read_chat_with_live_run(client: TestClient, db: Session, redis: Redis) -> None:
    chat = create_chat(db)
    run = start_run(db, chat)
    redis.set(run_alive_key(run.id), 1, ex=30)

    r = client.get(url(chat.id))

    assert r.status_code == 200
    assert r.json()["active_run_id"] == str(run.id)
    db.refresh(run)
    assert run.status == RunStatus.running


def test_read_chat_with_stale_run_clears_it(client: TestClient, db: Session) -> None:
    chat = create_chat(db)
    run = start_run(db, chat)
    # No heartbeat key in Redis: the worker is gone.

    r = client.get(url(chat.id))

    assert r.status_code == 200
    assert r.json()["active_run_id"] is None
    db.refresh(chat)
    db.refresh(run)
    assert chat.active_run_id is None
    assert run.status == RunStatus.error
    assert run.error == "Run heartbeat expired"
    assert run.finished_at is not None


def test_stale_cleanup_keeps_newer_run(
    client: TestClient, db: Session, redis: Redis
) -> None:
    """A dead run must not release a chat that a newer run has already taken."""
    from app import crud

    chat = create_chat(db)
    old_run = start_run(db, chat)
    new_run = start_run(db, chat)
    redis.set(run_alive_key(new_run.id), 1, ex=30)

    crud.fail_stale_run(session=db, chat=chat, run_id=old_run.id, reason="dead")

    db.refresh(chat)
    assert chat.active_run_id == new_run.id
    assert client.get(url(chat.id)).json()["active_run_id"] == str(new_run.id)
