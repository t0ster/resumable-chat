# Resumable Chat

FastAPI chat backend in which LLM generation runs in the background, so a
client can disconnect and rejoin the stream. Layout follows
[full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template).

## Stack

- LangGraph (`StateGraph(MessagesState)`) with the Postgres checkpointer: a chat
  is a LangGraph thread (`thread_id` = chat id) and its messages are the
  thread's state. The model comes from `init_chat_model(LLM_MODEL)`.
- FastAPI + SQLModel on Postgres: chats (title, `active_run_id`) and runs
- Redis: run heartbeats now; Redis Streams for run events next

## Run locally

```bash
cp .env.example .env          # already done once
docker compose up -d          # Postgres + Redis
cd backend
uv sync
uv run bash scripts/prestart.sh   # creates app + checkpoint tables, seeds a demo chat, logs its id
uv run fastapi dev app/main.py
```

Docs: http://localhost:8000/docs

## Endpoints

| Method | Path | Status |
| - | - | - |
| GET | `/api/v1/chats/{chat_id}` | done |
| POST | `/api/v1/chats/{chat_id}/runs/stream` | todo |
| GET | `/api/v1/chats/{chat_id}/runs/{run_id}/stream` | todo |
| POST | `/api/v1/chats/{chat_id}/runs/{run_id}/cancel` | todo |

### `GET /api/v1/chats/{chat_id}`

```json
{
  "id": "…",
  "title": "Demo chat",
  "created_at": "…",
  "updated_at": "…",
  "messages": [
    {"id": "lc_…", "role": "user", "parts": [{"type": "text", "text": "Hi!", "state": "done"}]},
    {"id": "lc_…", "role": "assistant", "parts": [{"type": "step-start"}, {"type": "text", "text": "Hello! How can I help?", "state": "done"}]}
  ],
  "active_run_id": null
}
```

- `messages` is the thread's latest checkpoint, converted from LangChain
  messages to AI SDK `UIMessage`s (`app/agent/ui_messages.py`). An assistant
  turn (AI → tool results → AI) becomes one `UIMessage` with the first AI
  message's id; tool calls become `dynamic-tool` parts with their results.
  During a run it includes the new user message but not the reply in progress.
- `active_run_id` set means a run is generating: join its stream.
- If a run is marked active but its heartbeat key (`run:{id}:alive`) has
  expired, the worker died. The endpoint marks the run `error`, clears
  `active_run_id` (only if that run is still the active one) and returns `null`.

## Tests

```bash
cd backend
uv run bash scripts/test.sh   # SQLite + fakeredis + in-memory checkpointer, no services needed
uv run bash scripts/lint.sh
```

## Not yet

- Auth / chat ownership (the template's `CurrentUser` can drop in)
- Alembic migrations (tables come from `create_all` for now)
