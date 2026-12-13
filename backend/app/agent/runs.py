"""Runs: graph executions in a background task, streamed through Redis.

The worker appends every run event to `run:{id}:events`; HTTP responses only
tail that stream, so a client that disconnects stops reading, never the run.
They convert it to the AI SDK UI message stream (app/agent/ui_stream.py).
Key layout: README, "Stack".

Events follow the LangGraph Agent Server's `messages-tuple` stream mode:
`metadata` ({"run_id"}) first, then `messages` ([LangChain message chunk,
LangGraph metadata]) per token, then `error` if the run failed, and `end`.
A run whose worker stopped early (shutdown, crash) ends with an `error`
(INTERRUPTED) instead: written by the worker if it could, else added by
readers once its heartbeat is gone.
"""

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any, cast

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from redis.asyncio import Redis
from sqlmodel.ext.asyncio.session import AsyncSession

from app import crud
from app.agent.graph import ChatGraph, thread_config
from app.agent.ui_stream import ERROR_TEXT, INTERRUPTED_TEXT
from app.core.config import settings
from app.core.redis import run_alive_key, run_cancel_key, run_events_key, run_key
from app.models import Chat

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], AsyncSession]
# A run event: (name, JSON-encoded data), as stored in run:{id}:events.
# Clients get them converted to the AI SDK UI message stream (ui_stream.py).
Event = tuple[str, str]

END: Event = ("end", "null")
# Not shown to the client: details go to the server log.
ERROR: Event = (
    "error",
    json.dumps({"error": "RunError", "message": ERROR_TEXT}),
)
INTERRUPTED: Event = (
    "error",
    json.dumps({"error": "RunInterrupted", "message": INTERRUPTED_TEXT}),
)
# How often the worker renews its heartbeat and checks for a cancel request.
HEARTBEAT_INTERVAL_SECONDS = 1.0
# How long a reader blocks on the event stream before checking the heartbeat.
READ_BLOCK_MS = 5000

# Running workers. asyncio keeps only weak references to tasks; tests await these.
RUN_TASKS: set[asyncio.Task[None]] = set()


class RunConflictError(Exception):
    """The chat already has a run in progress."""


async def start_run(
    *,
    session: AsyncSession,
    session_factory: SessionFactory,
    redis: Redis,
    graph: ChatGraph,
    chat: Chat,
    message: HumanMessage,
) -> uuid.UUID:
    """Append `message` to the chat and generate the reply in the background."""
    run_id = uuid.uuid4()
    # Heartbeat first: GET /chats/{id} must never see the run without it.
    async with redis.pipeline() as pipe:
        pipe.hset(run_key(run_id), "chat_id", str(chat.id))
        pipe.expire(run_key(run_id), settings.RUN_SAFETY_TTL_SECONDS)
        pipe.set(run_alive_key(run_id), 1, ex=settings.RUN_HEARTBEAT_TTL_SECONDS)
        await pipe.execute()
    if not await crud.claim_run(session=session, chat=chat, run_id=run_id):
        await redis.delete(run_key(run_id), run_alive_key(run_id))
        raise RunConflictError
    await _append(redis, run_id, ("metadata", json.dumps({"run_id": str(run_id)})))
    task = asyncio.create_task(
        _work(
            run_id=run_id,
            chat_id=chat.id,
            message=message,
            session_factory=session_factory,
            redis=redis,
            graph=graph,
        ),
        name=_task_name(run_id),
    )
    RUN_TASKS.add(task)
    task.add_done_callback(RUN_TASKS.discard)
    return run_id


async def read_events(redis: Redis, run_id: uuid.UUID) -> AsyncIterator[Event]:
    """The run's events, from the start, until `end`.

    If the worker's heartbeat is gone and nothing more was written, ends
    with INTERRUPTED instead.
    """
    last_id = "0-0"
    while True:
        # Checked before reading: whatever a dead worker wrote is read below.
        alive = await redis.exists(run_alive_key(run_id))
        response = await redis.xread(
            {run_events_key(run_id): last_id},
            count=100,
            block=READ_BLOCK_MS if alive else None,
        )
        if not response:
            if not alive:
                yield INTERRUPTED
                return
            continue
        entries = cast(list[tuple[str, dict[str, str]]], response[0][1])
        for entry_id, fields in entries:
            last_id = entry_id
            yield fields["event"], fields["data"]
            if fields["event"] == END[0]:
                return


async def _work(
    *,
    run_id: uuid.UUID,
    chat_id: uuid.UUID,
    message: HumanMessage,
    session_factory: SessionFactory,
    redis: Redis,
    graph: ChatGraph,
) -> None:
    cancel_requested = asyncio.Event()
    generation = asyncio.create_task(
        _generate(
            run_id=run_id, chat_id=chat_id, message=message, redis=redis, graph=graph
        )
    )
    heartbeat = asyncio.create_task(
        _heartbeat(redis, run_id, generation, cancel_requested)
    )
    tail: list[Event] = []
    try:
        await generation
    except asyncio.CancelledError:
        if not cancel_requested.is_set():
            # The worker itself is cancelled (shutdown outlasted drain_runs):
            # end the run as interrupted, then let the cancellation through.
            # If even this fails, readers add INTERRUPTED once the heartbeat
            # expires, and the next GET /chats/{id} releases the chat.
            heartbeat.cancel()
            await _end(run_id, chat_id, session_factory, redis, INTERRUPTED)
            raise
    except Exception:
        logger.exception("Run %s failed", run_id)
        tail.append(ERROR)
    finally:
        heartbeat.cancel()
    await _end(run_id, chat_id, session_factory, redis, *tail)


async def drain_runs(timeout: float) -> None:
    """On shutdown: let running replies finish for up to `timeout` seconds,
    then cancel the rest (each ends as interrupted)."""
    if not RUN_TASKS:
        return
    logger.info("Waiting for %d run(s) to finish", len(RUN_TASKS))
    _, pending = await asyncio.wait(set(RUN_TASKS), timeout=timeout)
    if not pending:
        return
    logger.warning("Interrupting %d run(s) still going at shutdown", len(pending))
    for task in pending:
        task.cancel()
    # Brief: each only writes its ending.
    await asyncio.wait(pending, timeout=5)


def interrupt_run(run_id: uuid.UUID) -> bool:
    """Cancel the run's worker as shutdown would (for e2e tests); False if
    it is not running in this process."""
    for task in RUN_TASKS:
        if task.get_name() == _task_name(run_id):
            return task.cancel()
    return False


def _task_name(run_id: uuid.UUID) -> str:
    return f"run:{run_id}"


async def _end(
    run_id: uuid.UUID,
    chat_id: uuid.UUID,
    session_factory: SessionFactory,
    redis: Redis,
    *tail: Event,
) -> None:
    """Release the chat and end the run's event stream with `tail`, then END."""
    # A partial reply is not saved: the checkpoint only gets whole node
    # outputs, so a failed or cancelled run leaves just the user message.
    # Release before END: a client reloads the chat when it reads END, and
    # must not see the run still active then.
    async with session_factory() as session:
        await crud.release_run(session=session, chat_id=chat_id, run_id=run_id)
    await _append(redis, run_id, *tail, END)
    async with redis.pipeline() as pipe:
        pipe.expire(run_key(run_id), settings.RUN_STREAM_TTL_SECONDS)
        pipe.expire(run_events_key(run_id), settings.RUN_STREAM_TTL_SECONDS)
        pipe.delete(run_alive_key(run_id), run_cancel_key(run_id))
        await pipe.execute()


async def _generate(
    *,
    run_id: uuid.UUID,
    chat_id: uuid.UUID,
    message: HumanMessage,
    redis: Redis,
    graph: ChatGraph,
) -> None:
    assistant_message_id: str | None = None
    async for item in graph.astream(
        {"messages": [message]}, thread_config(chat_id), stream_mode="messages"
    ):
        chunk, metadata = cast(tuple[BaseMessage, dict[str, Any]], item)
        # The reply's id is the first AI message's (what to_ui_messages gives
        # the saved turn), known with its first token.
        new_id = None
        if assistant_message_id is None and isinstance(chunk, AIMessage):
            assistant_message_id = new_id = chunk.id
        data = json.dumps([chunk.model_dump(), metadata], default=str)
        await _append(redis, run_id, ("messages", data), assistant_message_id=new_id)


async def _heartbeat(
    redis: Redis,
    run_id: uuid.UUID,
    generation: asyncio.Task[None],
    cancel_requested: asyncio.Event,
) -> None:
    while True:
        async with redis.pipeline() as pipe:
            pipe.set(run_alive_key(run_id), 1, ex=settings.RUN_HEARTBEAT_TTL_SECONDS)
            pipe.exists(run_cancel_key(run_id))
            _, cancel = await pipe.execute()
        if cancel:
            cancel_requested.set()
            generation.cancel()
            return
        await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS)


async def _append(
    redis: Redis,
    run_id: uuid.UUID,
    *events: Event,
    assistant_message_id: str | None = None,
) -> None:
    key = run_events_key(run_id)
    async with redis.pipeline(transaction=False) as pipe:
        if assistant_message_id is not None:
            pipe.hset(run_key(run_id), "assistant_message_id", assistant_message_id)
        for event, data in events:
            pipe.xadd(key, {"event": event, "data": data})
        # Only if unset: finishing sets RUN_STREAM_TTL_SECONDS.
        pipe.expire(key, settings.RUN_SAFETY_TTL_SECONDS, nx=True)
        await pipe.execute()
