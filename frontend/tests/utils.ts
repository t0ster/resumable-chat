import type { APIRequestContext } from "@playwright/test"
import type { ChatSummary } from "@/lib/chats"

/** Unique per test, so tests don't see each other's chats. */
export function uniquePrefix(): string {
  return `e2e-${crypto.randomUUID().slice(0, 8)}`
}

/** Create a chat through the backend's dev-only API (via the frontend proxy). */
export async function createChat(
  request: APIRequestContext,
  chat: { title: string; updated_at?: Date }
): Promise<ChatSummary> {
  const res = await request.post("/api/private/chats", {
    data: { title: chat.title, updated_at: chat.updated_at?.toISOString() },
  })
  if (!res.ok()) {
    throw new Error(`createChat failed: ${res.status()} ${await res.text()}`)
  }
  return (await res.json()) as ChatSummary
}

/** Cancel the chat's running reply as a backend shutdown would (dev-only API). */
export async function interruptRun(
  request: APIRequestContext,
  chatId: string
): Promise<void> {
  const res = await request.post(`/api/private/chats/${chatId}/run/interrupt`)
  if (!res.ok()) {
    throw new Error(`interruptRun failed: ${res.status()} ${await res.text()}`)
  }
}
