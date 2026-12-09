# Resumable Chat

FastAPI chat backend in which LLM generation runs in the background, so a
client can disconnect and rejoin the stream. Layout follows
[full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template).

## Stack

- FastAPI + SQLModel on Postgres: chats, messages and runs
- Redis: run heartbeats now; Redis Streams for run events next

## Run locally

```bash
cp .env.example .env          # already done once
docker compose up -d          # Postgres + Redis
cd backend
uv sync
uv run bash scripts/prestart.sh   # creates tables, seeds a demo chat, logs its id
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
    {"id": "…", "role": "user", "parts": [{"type": "text", "text": "Hi!"}], "created_at": "…"}
  ],
  "active_run_id": null
}
```

- `messages` holds only completed messages, in AI SDK `UIMessage` shape.
- `active_run_id` set means a run is generating: join its stream.
- If a run is marked active but its heartbeat key (`run:{id}:alive`) has
  expired, the worker died. The endpoint marks the run `error`, clears
  `active_run_id` (only if that run is still the active one) and returns `null`.

## Tests

```bash
cd backend
uv run bash scripts/test.sh   # SQLite + fakeredis, no services needed
uv run bash scripts/lint.sh
```

## Not yet

- Auth / chat ownership (the template's `CurrentUser` can drop in)
- Alembic migrations (tables come from `create_all` for now)
