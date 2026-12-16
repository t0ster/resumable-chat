# Resumable Chat

FastAPI chat backend in which LLM generation runs in the background, so a
client can disconnect and rejoin the stream. Layout follows
[full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template).

## Stack

- LangGraph (`StateGraph(MessagesState)`) with the Postgres checkpointer: a chat
  is a LangGraph thread (`thread_id` = chat id) and its messages are the
  thread's state. The model comes from `init_chat_model(LLM_MODEL)` (`echo`: the e2e fake model).
- FastAPI + SQLModel on Postgres: chats (title, `active_run_id`). There is no
  runs table: `active_run_id` is the only durable run state.
- Redis: everything else about a run, keyed by run id:

  | Key | Holds | Lifetime |
  | - | - | - |
  | `run:{id}` | hash: `chat_id`, `assistant_message_id` (set with the first token) | `RUN_SAFETY_TTL_SECONDS` at start, `RUN_STREAM_TTL_SECONDS` after finish |
  | `run:{id}:events` | Redis Stream of the run's events (`event`, `data`), ending with `end` | same as `run:{id}` |
  | `run:{id}:alive` | heartbeat, renewed every second by the worker | `RUN_HEARTBEAT_TTL_SECONDS` |
  | `run:{id}:cancel` | cancel request, checked by the worker every second | deleted when the run ends |

  No URL has a run id: a chat has at most one run in progress, found from
  `active_run_id`. The run id only shows in the stream's `metadata` event.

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
| POST | `/api/v1/chats` | done |
| GET | `/api/v1/chats/{chat_id}/stream` | done |
| DELETE | `/api/v1/chats/{chat_id}/stream` (cancel) | todo |

The stream endpoints are the shape AI SDK's `DefaultChatTransport` expects
(`api: "/api/chats"`: it POSTs there and rejoins at `{api}/{chatId}/stream`).
The frontend proxies `/api/*` to `/api/v1/*`.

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
- `active_run_id` set means a run is generating: rejoin it with
  `GET /chats/{chat_id}/stream`.
- If a run is marked active but its heartbeat key (`run:{id}:alive`) has
  expired, the worker died. The endpoint clears
  `active_run_id` (only if that run is still the active one) and returns `null`.

### `POST /api/v1/chats`

Body: what useChat's default transport sends (`{id, messages, trigger,
messageId}`). `id` is the chat id (a UUID, picked by the client). Only the
last message is used and must be a user message with text parts (422
otherwise). The rest of the history is already in the thread.
A chat that does not exist yet is created (untitled), like the LangGraph
Agent Server's `if_not_exists: "create"`. 409 if the chat has a live run.

Response: AI SDK UI message stream (SSE, `x-vercel-ai-ui-message-stream:
v1`), what useChat reads. Redis stores the run's events in the LangGraph
Agent Server's `messages-tuple` format instead:

```text
event: metadata
data: {"run_id": "…"}

event: messages
data: [{"type": "AIMessageChunk", "content": "Hel", "id": "lc_run--…", …}, {"langgraph_node": "agent", …}]

event: error            (only if the run failed)
data: {"error": "RunError", "message": "An error occurred."}

event: end
data: null
```

- Each reader converts those events from the start (`app/agent/ui_stream.py`):
  `start` (with `messageId`, the first AI message's id, the same as
  `to_ui_messages` gives the saved turn), a step per AI message, `text-*` /
  `reasoning-*` per content block, tool calls as `dynamic` tool parts, then
  `finish` and `[DONE]`. A failed run ends with `{"type": "error",
  "errorText": "An error occurred."}` and `[DONE]`, no `finish`.
- The run is an `asyncio` task in the API process (`app/agent/runs.py`). It
  claims the chat (`active_run_id` set only if empty, `updated_at` bumped),
  appends the user message to the thread (keeping its UIMessage id) and
  streams the graph with `stream_mode="messages"`.
- Every event goes to `run:{id}:events`; the response only tails that stream.
  A client disconnect stops the reader, never the run.
- A failed or cancelled run does not save the partial reply: the thread
  keeps only the user message. A cancelled run ends with `end` alone, so its UI stream ends with `finish`
  like a finished one (no `abort`). Then
  `active_run_id` is cleared (only if still this run) and the Redis keys get
  `RUN_STREAM_TTL_SECONDS`.
- A process that dies mid-run leaves the chat to the stale-run check of
  `GET /chats/{chat_id}` and `GET /chats/{chat_id}/stream`.

### `GET /api/v1/chats/{chat_id}/stream`

Rejoins the chat's run in progress (useChat's `resume`): the same UI message
stream as the `POST`, replayed from `run:{id}:events`' start, then live until
the run ends. Several readers can follow one run.

- 204 if the chat has no run in progress, including one that has finished or
  whose worker died (the same stale-run check as `GET /chats/{chat_id}`).
- 404 if the chat does not exist.
- A run that ends while the rejoin starts is still replayed to its end: its
  events outlive it by `RUN_STREAM_TTL_SECONDS`.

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
Both e2e backends run a fake model, `LLM_MODEL=echo`
(`backend/app/agent/echo_model.py`), so sending (`tests/chat-send.spec.ts`)
goes through the whole stack without a key. It streams `Echo: <message>` word
by word; in the message, `[think]` streams a reasoning block first and
`[fail-once]` fails the first try of that message (Retry then succeeds).
Tool calls are covered only by the backend unit tests.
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
managed with bun. It lists chats, starts new ones and sends messages.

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
  its status and stream headers (`content-type`, `cache-control`,
  `x-vercel-ai-ui-message-stream`, `x-accel-buffering`) passed through. New backend endpoints need no frontend change.
- Loaders use `apiFetch("/api/...")`: in the browser a normal fetch through the
  route; during SSR it calls `proxyToBackend` in-process (no request to its own
  origin).
- Pages sit in the pathless `_app` layout (`src/routes/_app.tsx`): a shadcn
  Sidebar listing chats from `GET /chats`, newest first. The loader fetches
  the first page once (`shouldReload: false`); "Load more" follows
  `next_cursor` and appends. On mobile the sidebar is a sheet that closes when
  a chat opens. `/` asks to pick a chat; "New chat" opens `/chats/new`.
- The open chat's AI SDK `Chat` lives in `ActiveChatProvider`
  (`src/lib/active-chat.tsx`), mounted in the `_app` layout, not in the page:
  pages call `getChat(id, messages)` and `useChat({ chat })`. A page change
  does not stop a reply (an external `Chat` is not stopped on unmount), so the
  new-chat page can move to its own URL mid-reply. One chat at a time: opening
  another starts a fresh `Chat` from its loader; a reply left behind keeps
  streaming in the background and the run goes on.
- `/chats/new` makes the chat id with `uuid` (v4); the backend
  creates the chat on the first message. Once that request returns 200 (the
  chat exists), the provider `navigate`s to `/chats/{id}` (replace) while the
  reply streams.
- `/chats/$chatId` loads the chat and renders it (`src/components/chat-view.tsx`)
  with shadcn's AI Elements patterns: Chat (`message-scroller`, `message`,
  `bubble`), Reasoning and Tool (`trace`, `code-block`), Prompt Input
  (`input-group`). Assistant text is markdown via Streamdown. 404 and 422
  render "Chat not found" / "Invalid chat id".
- Sending: a `DefaultChatTransport` (`api: "/api/chats"`) posts only the new
  message (the backend has the history). Enter sends, Shift+Enter adds a
  line. When the reply ends (or fails) the loader reloads; its saved
  messages replace useChat's whenever nothing is streaming. A failed reply shows its error and a Retry
  (`regenerate`, which resends the same user message).
- A run this page did not start (`active_run_id` set on load: another tab, or
  a reload mid-reply) is rejoined: `useChat`'s `resume` is on while the loaded
  chat has `active_run_id`, so it calls `GET /api/chats/{id}/stream`, which
  replays the reply from the start and follows it. Until that streams, it
  shows "Generating a reply" and sending is disabled. A 204 (the run ended
  after the page loaded) reloads the chat. Idle chats make no rejoin request.
- The sidebar reloads its first page when a send's request returns 200 and
  when a reply ends, and puts it on top of the chats already loaded (no
  duplicates; "Load more" keeps its cursor), so new and updated chats move up.
- UI components are shadcn CLI output in `src/components/ui/` (plus
  `code-block`'s `src/lib/highlighter.tsx` and `src/hooks/use-highlighted-code.ts`,
  `sidebar`'s `src/hooks/use-mobile.ts`),
  kept as generated and not linted: `bunx shadcn@latest add <name>`.

## Not yet

- Auth / chat ownership (the template's `CurrentUser` can drop in)
- Alembic migrations (tables come from `create_all` for now)
