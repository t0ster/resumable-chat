# Resumable Chat

A full-stack template for AI chat and agent apps: FastAPI + LangGraph backend,
TanStack Start + AI SDK frontend, Postgres and Redis.

What it has now:

- Resumable streaming: replies run in the background, so a reload rejoins the
  reply where it is, and after a lost connection Reconnect does.
- AI SDK UI message streams with text, reasoning and tool-call parts, and a
  chat UI that renders them.
- Any `init_chat_model` model or OpenAI/Anthropic-compatible gateway; a fake
  `echo` model for tests.
- Google sign-in; each user sees only their own chats.
- Tests against real Postgres and Redis, Playwright e2e, CI, AWS CDK infra.

## How resumable streaming works

- `POST /chats` starts a run: an `asyncio` task in the API process that
  streams the LangGraph graph. Every event goes to the Redis stream
  `run:{id}:events`; the response only tails it, so a client that disconnects
  stops reading, never the run.
- Any reader converts the events to an AI SDK UI message stream from the start
  (`app/agent/ui_stream.py`), so a late reader gets the same stream as the
  first one.
- `GET /chats/{chat_id}/stream` rejoins: it replays the events, then follows
  live. 204 when there is no run in progress. The frontend rejoins when a
  chat opens (`useChat`'s `resume: true`). A stream that was cut (no
  `finish` part, a network error, a 5xx), the rejoin's included, is not
  retried: it shows Reconnect (`chat.resumeStream()`), and sending is off
  meanwhile. Only a 204 for a run that was in progress fetches the chat
  again; after a reply the streamed messages are kept as they are.
- The worker renews a heartbeat (`run:{id}:alive`) every second. If it is
  gone, the worker died: readers end the stream as interrupted, and the next
  read of the chat clears its `active_run_id`. The UI then shows Retry.
- `chat.active_run_id` is the only durable run state; there is no runs table.
  A run's Redis keys expire `RUN_STREAM_TTL_SECONDS` after it ends. No URL has
  a run id: a chat has at most one run in progress.
- On shutdown the API waits for running replies (`RUN_SHUTDOWN_TIMEOUT_SECONDS`),
  then ends the rest as interrupted. A failed or interrupted reply is not
  saved: the chat keeps only the user message.

## Stack

- Backend (`backend/`, uv): FastAPI, SQLModel on Postgres, Redis. A chat is a
  LangGraph thread (`thread_id` = chat id, Postgres checkpointer); the model is
  `init_chat_model(LLM_MODEL)`.
- Frontend (`frontend/`, bun): TanStack Start, AI SDK `useChat`, shadcn/ui.
  The server route `src/routes/api/$.ts` proxies `/api/*` to the backend's
  `/api/v1/*` (`BACKEND_URL`), streams included.
- Tests: pytest against real Postgres and Redis, Playwright e2e with a fake
  model (`LLM_MODEL=echo`).
- Infra: AWS CDK in `infra/aws-cdk-ecs/`. CI deploys `main` to LocalStack.

## Run locally

```bash
cp .env.example .env          # LLM_MODEL + key, GOOGLE_CLIENT_ID/SECRET
docker compose up -d          # Postgres + Redis

cd backend
uv sync
uv run bash scripts/prestart.sh   # migrations
uv run fastapi dev app/main.py    # API docs: http://localhost:8000/docs

cd frontend
bun install
cp .env.example .env              # BACKEND_URL
bun run dev                       # http://localhost:3000
```

## API

| Method | Path | |
| - | - | - |
| GET | `/api/v1/oauth/google/login` | Sign in with Google; the callback sets the `session` cookie |
| POST | `/api/v1/logout` | Clear the `session` cookie |
| GET | `/api/v1/chats` | Chats, most recently updated first; cursor paged (`next_cursor`) |
| GET | `/api/v1/chats/{chat_id}` | A chat with its saved messages (AI SDK `UIMessage`s) and `active_run_id` |
| POST | `/api/v1/chats` | Send a message and stream the reply. Body: AI SDK's default `{id, messages, trigger, messageId}`; `id` is the chat id, created if new. 409 during a run |
| GET | `/api/v1/chats/{chat_id}/stream` | Rejoin the run in progress; 204 if none, 404 if no such chat |
| DELETE | `/api/v1/chats/{chat_id}/stream` | Cancel the run (todo) |
| POST | `/api/v1/private/login`, `/api/v1/private/chats` | Test sign-in and test data (`ENVIRONMENT=local` only) |

Chat routes need sign-in (401) and only see your chats (404 otherwise).
The stream endpoints are the shape AI SDK's `DefaultChatTransport` expects
(`api: "/api/chats"`): responses are UI message streams (SSE,
`x-vercel-ai-ui-message-stream: v1`). Details are in each route's docstring,
shown in `/docs`.

## Tests

```bash
cd backend
uv run bash scripts/test.sh   # database <POSTGRES_DB>_test, Redis DB 14
uv run bash scripts/lint.sh

cd frontend
bun run lint && bun run typecheck
bunx playwright install chromium   # once
bun run e2e
```

`bun run e2e` starts its own backend (:8003) and production frontend
(:3001) against the local Postgres and Redis, on the database
`resumable_chat_e2e` and Redis DB 14, both reset on start, and
`oidc-provider-mock` (via `uvx`) in place of Google. To run the whole
stack in Docker instead (as CI does):

```bash
docker compose -p resumable-chat-e2e -f compose.yml -f compose.e2e.yml run --rm --build playwright
docker compose -p resumable-chat-e2e -f compose.yml -f compose.e2e.yml down -v
```

The echo model streams `Echo: <message>` word by word; `[think]` in the
message adds a reasoning block, `[fail-once]` fails its first try.

## Roadmap

- Cancel a reply (`DELETE /chats/{chat_id}/stream`)
- Tools in the agent graph
- Background workers outside the API process
- RAG
