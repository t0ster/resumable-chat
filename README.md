# FastAPI × LangGraph × TanStack Start

[![CI](https://github.com/t0ster/resumable-chat/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/t0ster/resumable-chat/actions/workflows/ci.yml)

A full-stack AI chat example showing how to stream LangGraph responses from a Python API to a TypeScript frontend and deploy both services on AWS.

**Streaming a Markdown table** · 11s

https://github.com/user-attachments/assets/0bc5ec71-f373-4248-af6e-b4e6fa86d2f2

**Resuming a reply after a page reload** · 12s

https://github.com/user-attachments/assets/11136534-b56a-4a88-819a-d5434f09c329

## Stack and features

- **Frontend** — [TanStack Start](https://tanstack.com/start) and [shadcn/ui](https://ui.shadcn.com/) render streaming replies, reasoning and tool calls.
- **Backend** — [FastAPI](https://fastapi.tiangolo.com/) runs [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) and handles Google sign-in. Each user has a private chat history.
- **Storage** — PostgreSQL stores conversations and graph checkpoints. Redis Streams let browsers rejoin a reply in progress.
- **Deployment** — The [AWS CDK stack](infra/aws-cdk-ecs/) defines the application and its infrastructure in Python.

## Quickstart

Install [uv](https://docs.astral.sh/uv/), [Bun](https://bun.sh/) and Node.js. From the repository root, copy the environment file and start PostgreSQL and Redis.

```sh
cp -n .env.example .env
docker compose up -d --wait
```

Already running both services? Skip Docker Compose and set `POSTGRES_*` and `REDIS_URL` in `.env`.

- **Required for sign-in** — Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env`. Register `http://localhost:3000/api/oauth/google/callback` as the redirect URI for your Google OAuth web client.
- **Optional model credentials** — Set `LLM_MODEL=echo` to stream your own words back without an API key. To use a model provider or gateway, see [.env.example](.env.example).

Run migrations and start [FastAPI](http://localhost:8000/docs).

```sh
cd backend
uv sync
uv run bash scripts/prestart.sh
uv run fastapi dev app/main.py
```

In a second terminal, start the frontend from the repository root.

```sh
cd frontend
cp -n .env.example .env
bun install
bun run dev
```

Open [localhost:3000](http://localhost:3000), sign in and send a message.

## Architecture

TanStack Start [proxies browser requests](frontend/src/lib/backend.ts) to FastAPI. The backend [translates LangGraph events](backend/app/agent/ui_stream.py) into the [AI SDK UI Message Stream protocol](https://ai-sdk.dev/docs/ai-sdk-ui/stream-protocol), so React can consume them with `useChat`.

Each reply runs in a [background task](backend/app/agent/runs.py) inside FastAPI. On reload, the browser replays buffered events from Redis and follows the live stream. If the API process stops, the run ends and the user can retry.

## AWS deployment

An Application Load Balancer routes traffic to the frontend on ECS Fargate. The frontend reaches the private FastAPI service through AWS Cloud Map. Amazon RDS hosts PostgreSQL and ElastiCache hosts Redis.

See the [AWS deployment guide](infra/aws-cdk-ecs/README.md) for HTTPS, credentials and CDK commands.

## Verification

Run from the repository root with PostgreSQL and Redis available. Reserve Redis DB 14 for tests. Both pytest and local Playwright runs clear it, so run them separately.

```sh
(cd backend && uv run bash scripts/lint.sh && uv run bash scripts/test.sh)
(cd frontend && bun run lint && bun run check && bun run typecheck && bun run build)
```

**End-to-end tests.** [Playwright](frontend/playwright.config.ts) starts FastAPI and a production frontend build on separate ports, recreates the `resumable_chat_e2e` database and uses a mock OpenID provider and an echo model. No Google or model credentials are needed.

```sh
cd frontend
bunx playwright install chromium
bun run e2e
```

**CI/CD.** [GitHub Actions](.github/workflows/ci.yml) selects checks by changed files and runs Playwright against Docker Compose. After checks and approval, the workflow deploys `main` to LocalStack and runs smoke tests.
