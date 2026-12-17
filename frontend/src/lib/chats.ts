import { notFound, redirect } from "@tanstack/react-router"
import type { UIMessage } from "ai"
import { UnauthorizedError } from "@/lib/auth"
import { apiFetch } from "@/lib/backend"

export type ChatSummary = {
  id: string
  title: string | null
  created_at: string
  updated_at: string
}

export type Chat = ChatSummary & {
  messages: Array<UIMessage>
  active_run_id: string | null
}

/** A page of `GET /chats`: most recently updated first. */
export type ChatList = {
  data: Array<ChatSummary>
  /** Pass back as `cursor` for the next page; null on the last page. */
  next_cursor: string | null
}

export async function fetchChats(cursor?: string): Promise<ChatList> {
  const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""
  const res = await apiFetch(`/api/chats${query}`)
  if (res.status === 401) throw new UnauthorizedError()
  if (!res.ok) {
    throw new Error(`Failed to load chats (${res.status})`)
  }
  return (await res.json()) as ChatList
}

export type ChatNotFoundData = { reason: "not-found" | "invalid-id" }

export async function fetchChat(chatId: string): Promise<Chat> {
  const res = await apiFetch(`/api/chats/${encodeURIComponent(chatId)}`)
  // "/" shows the sign-in page.
  if (res.status === 401) throw redirect({ to: "/" })
  if (res.status === 404) {
    throw notFound({ data: { reason: "not-found" } satisfies ChatNotFoundData })
  }
  if (res.status === 422) {
    throw notFound({
      data: { reason: "invalid-id" } satisfies ChatNotFoundData,
    })
  }
  if (!res.ok) {
    throw new Error(`Failed to load chat (${res.status})`)
  }
  return (await res.json()) as Chat
}
