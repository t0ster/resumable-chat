# Resumable Chat

FastAPI chat backend in which LLM generation runs in the background, so a
client can disconnect and rejoin the stream. Layout follows
[full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template).

## Stack

- LangGraph (`StateGraph(MessagesState)`) with the Postgres checkpointer: a chat
  is a LangGraph thread (`thread_id` = chat id) and its messages are the
  thread's state. The model comes from `init_chat_model(LLM_MODEL)`.
- FastAPI + SQLModel on Postgres: chats (title, `active_run_id`). There is no
  runs table: `active_run_id` is the only durable run state.
- Redis: everything else about a run, keyed by run id:

  | Key | Holds | Lifetime |
  | - | - | - |
  | `run:{id}` | hash: `chat_id`, `assistant_message_id` | safety TTL at start, `RUN_STREAM_TTL_SECONDS` after finish |
  | `run:{id}:events` | Redis Stream of UI stream parts | same as `run:{id}` |
  | `run:{id}:alive` | heartbeat, renewed by the worker | `RUN_HEARTBEAT_TTL_SECONDS` |
  | `run:{id}:cancel` | cancel request | short |

  Joining a run reads `run:{id}`: missing means expired or unknown (404, the
  client refetches the chat); its `chat_id` must match the URL. Only the
  heartbeat is used so far.

## Run locally

```bash
cp .env.example .env          # already done once
docker compose up -d          # Postgres + Redis
cd backend
uv sync
uv run bash scripts/prestart.sh   # creates app + checkpoint tables (no seed data)
uv run fastapi dev app/main.py
```

Docs: http://localhost:8000/docs

## Endpoints

| Method | Path | Status |
| - | - | - |
| GET | `/api/v1/chats` | done |
| GET | `/api/v1/chats/{chat_id}` | done |
| POST | `/api/v1/private/chats` | done, `ENVIRONMENT=local` only (e2e test data) |
| POST | `/api/v1/chats/{chat_id}/runs/stream` | todo |
| GET | `/api/v1/chats/{chat_id}/runs/{run_id}/stream` | todo |
| POST | `/api/v1/chats/{chat_id}/runs/{run_id}/cancel` | todo |

### `GET /api/v1/chats`

```json
{
  "data": [{"id": "…", "title": "Demo chat", "created_at": "…", "updated_at": "…"}],
  "next_cursor": "eyJ1cGRhdGVkX2F0Ijo…"
}
```

- Most recently updated first; ties on `updated_at` broken by `id` (both
  desc). Index `ix_chat_updated_at_id` backs it.
- Cursor (keyset) paging: `?limit=` (1–100, default 50) and `?cursor=` set to
  the previous page's `next_cursor`, which is `null` on the last page. The
  cursor is opaque (base64 of the last row's `updated_at` and `id`); a
  malformed one is a 422. No total count.
- No messages or `active_run_id`: get those from `GET /chats/{chat_id}`.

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
  expired, the worker died. The endpoint clears
  `active_run_id` (only if that run is still the active one) and returns `null`.

## Tests

```bash
cd backend
uv run bash scripts/test.sh   # needs dev-infra Postgres + Redis (`devenv up`); uses <POSTGRES_DB>_test and Redis DB 14
uv run bash scripts/lint.sh
```

## E2E tests

Playwright, in `frontend/tests/`. Tests create their data through the
backend's dev-only `POST /api/v1/private/chats` (mounted when
`ENVIRONMENT=local`), never the database, so they run against any stack.
`PLAYWRIGHT_BASE_URL` picks the mode:

- **Unset: local infra** (Postgres/Redis already running, credentials from the
  root `.env`). Playwright starts its own backend on :8003 and the
  production frontend server on :3001 (`E2E_BACKEND_PORT` /
  `E2E_FRONTEND_PORT` to change); dev servers are left alone. The backend
  (`backend/scripts/e2e.sh`) first drops and recreates `resumable_chat_e2e`
  and flushes Redis DB 14 (`app/e2e_reset.py` refuses a name not ending in
  `_e2e`), then creates the tables. Override with `E2E_POSTGRES_DB` / `E2E_REDIS_URL`.
  Data stays after the run for debugging.

  ```bash
  cd frontend
  bunx playwright install chromium   # once
  bun run e2e                        # or: bunx playwright test --ui
  ```

- **Set: an existing stack.** Docker runs the whole stack from
  `compose.yml` + `compose.e2e.yml` under its own project name (own volume;
  Postgres/Redis unpublished, so no clash with local ones on 5432/6379):

  ```bash
  docker compose -p resumable-chat-e2e -f compose.yml -f compose.e2e.yml run --rm --build playwright
  docker compose -p resumable-chat-e2e -f compose.yml -f compose.e2e.yml down -v
  ```

  The report lands in `frontend/playwright-report/`.

## Frontend

`frontend/`: TanStack Start + AI SDK UI (`useChat`) + shadcn/ui (Tailwind v4),
managed with bun. Read-only for now: it shows existing chats; the composer is
disabled until the run endpoints exist.

```bash
cd frontend
bun install
cp .env.example .env   # sets BACKEND_URL (required)
bun run dev   # http://localhost:3000
bun run lint && bun run typecheck
bun run build && PORT=3000 bun run start   # production: Nitro server in .output/
```

- The browser only talks to the Start app. One catch-all server route,
  `src/routes/api/$.ts`, forwards `/api/*` to the backend's `/api/v1/*`
  (`proxyToBackend` in `src/lib/backend.ts`): method, body, query,
  `accept`/`content-type`/`last-event-id`, with the response streamed back and
  its status passed through. New backend endpoints need no frontend change.
- Loaders use `apiFetch("/api/...")`: in the browser a normal fetch through the
  route; during SSR it calls `proxyToBackend` in-process (no request to its own
  origin).
- Pages sit in the pathless `_app` layout (`src/routes/_app.tsx`): a shadcn
  Sidebar listing chats from `GET /chats`, newest first. The loader fetches
  the first page once (`shouldReload: false`); "Load more" follows
  `next_cursor` and appends. On mobile the sidebar is a sheet that closes when
  a chat opens. `/` asks to pick a chat.
- `/chats/$chatId` loads the chat and renders `useChat({ id, messages })`
  with shadcn's AI Elements patterns: Chat (`message-scroller`, `message`,
  `bubble`), Reasoning and Tool (`trace`, `code-block`), Prompt Input
  (`input-group`, disabled). Assistant text is markdown via Streamdown. A
  running "Generating a reply" line shows when `active_run_id` is set. 404 and
  422 render "Chat not found" / "Invalid chat id".
- UI components are shadcn CLI output in `src/components/ui/` (plus
  `code-block`'s `src/lib/highlighter.tsx` and `src/hooks/use-highlighted-code.ts`,
  `sidebar`'s `src/hooks/use-mobile.ts`),
  kept as generated and not linted: `bunx shadcn@latest add <name>`.

## Not yet

- Auth / chat ownership (the template's `CurrentUser` can drop in)
- Alembic migrations (tables come from `create_all` for now)
