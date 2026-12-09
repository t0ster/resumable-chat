import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"
import { v4 as uuidv4 } from "uuid"
import { useActiveChat } from "@/lib/active-chat"
import { ChatView } from "@/components/chat-view"

export const Route = createFileRoute("/_app/chats/new")({
  head: () => ({ meta: [{ title: "New chat" }] }),
  component: NewChatPage,
})

// The id is made here; the backend creates the chat on the first message.
// Once it has, the provider moves to /chats/{id} while the reply streams.
// uuid, not crypto.randomUUID: that needs a secure origin (HTTPS or
// localhost), and Docker e2e serves http://frontend:3000.
function NewChatPage() {
  const [id] = useState(() => uuidv4())
  const chat = useActiveChat().getChat(id, [], { isNew: true })
  return <ChatView chat={chat} title="New chat" />
}
