import { notFound } from "@tanstack/react-router"
import type { UIMessage } from "ai"
import { apiFetch } from "@/lib/backend"

export type Chat = {
  id: string
  title: string
  created_at: string
  updated_at: string
  messages: Array<UIMessage>
  active_run_id: string | null
}

export type ChatNotFoundData = { reason: "not-found" | "invalid-id" }

export async function fetchChat(chatId: string): Promise<Chat> {
  const res = await apiFetch(`/api/chats/${encodeURIComponent(chatId)}`)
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
