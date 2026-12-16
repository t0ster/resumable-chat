import { Link, createFileRoute, useRouter } from "@tanstack/react-router"
import type {
  ErrorComponentProps,
  NotFoundRouteProps,
} from "@tanstack/react-router"
import { useState } from "react"
import { useChat } from "@ai-sdk/react"
import { CircleAlertIcon, MessageSquareOffIcon } from "lucide-react"
import type { Chat, ChatNotFoundData } from "@/lib/chats"
import { fetchChat } from "@/lib/chats"
import { useActiveChat, useStreamEnd } from "@/lib/active-chat"
import { ChatLayout, ChatView } from "@/components/chat-view"
import { Button } from "@/components/ui/button"
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty"
import { Skeleton } from "@/components/ui/skeleton"

export const Route = createFileRoute("/_app/chats/$chatId")({
  loader: ({ params }) => fetchChat(params.chatId),
  head: ({ loaderData }) => ({
    meta: [{ title: loaderData?.title ?? "Chat" }],
  }),
  component: ChatPage,
  pendingComponent: ChatPending,
  notFoundComponent: ChatNotFound,
  errorComponent: ChatError,
})

function ChatPage() {
  const data = Route.useLoaderData()
  // Keyed: the route's component is kept across chats, its state must not be.
  return <ChatPageContent key={data.id} data={data} />
}

function ChatPageContent({ data }: { data: Chat }) {
  // Kept in the layout: a reply started on /chats/new keeps streaming here.
  // Its messages come from this first load only: after that, what useChat
  // streamed is the truth, and the chat is never reloaded after a reply.
  const chat = useActiveChat().getChat(data.id, data.messages)
  const { setMessages, status, resumeStream } = useChat({ chat })
  const busy = status === "submitted" || status === "streaming"

  // A run this tab is not streaming (another tab, a reload mid-reply, or a
  // cut stream) is never rejoined on its own: the user reconnects, which
  // replays the reply from the start (GET /api/chats/{id}/stream).
  // - active: found on load. lost: this tab's stream of it was cut, so it
  //   may have ended. checking: a reconnect or its 204 follow-up is pending.
  const [run, setRun] = useState<"none" | "active" | "lost" | "checking">(
    data.active_run_id === null ? "none" : "active"
  )
  useStreamEnd(chat, (end) => {
    if (end === "lost") return setRun("lost")
    if (end !== "gone") return setRun("none")
    // The run ended while nobody followed it: fetch the chat once, for its
    // saved reply (or none: then it shows as interrupted, with Retry).
    setRun("checking")
    fetchChat(data.id).then(
      (saved) => {
        setMessages(saved.messages)
        setRun(saved.active_run_id === null ? "none" : "active")
      },
      () => setRun("lost")
    )
  })
  const reconnect = () => {
    setRun("checking")
    void resumeStream()
  }

  return (
    <ChatView
      chat={chat}
      data={data}
      run={
        busy || run === "none"
          ? undefined
          : {
              lost: run === "lost",
              onReconnect: run === "checking" ? undefined : reconnect,
            }
      }
    />
  )
}

function ChatPending() {
  return (
    <ChatLayout>
      <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 p-4">
        <Skeleton className="ml-auto h-10 w-1/3 rounded-xl" />
        <Skeleton className="h-24 w-full" />
      </div>
    </ChatLayout>
  )
}

function ChatNotFound({ data }: NotFoundRouteProps) {
  const invalid =
    (data as ChatNotFoundData | undefined)?.reason === "invalid-id"
  return (
    <Empty className="min-h-svh">
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <MessageSquareOffIcon />
        </EmptyMedia>
        <EmptyTitle>
          {invalid ? "Invalid chat id" : "Chat not found"}
        </EmptyTitle>
        <EmptyDescription>
          {invalid
            ? "Chat ids are UUIDs. Check the link and try again."
            : "This chat does not exist or was deleted."}
        </EmptyDescription>
      </EmptyHeader>
      <EmptyContent>
        <Button asChild variant="outline">
          <Link to="/">Back to chats</Link>
        </Button>
      </EmptyContent>
    </Empty>
  )
}

function ChatError({ error }: ErrorComponentProps) {
  const router = useRouter()
  return (
    <Empty className="min-h-svh">
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <CircleAlertIcon />
        </EmptyMedia>
        <EmptyTitle>Could not load chat</EmptyTitle>
        <EmptyDescription>
          {error instanceof Error ? error.message : String(error)}
        </EmptyDescription>
      </EmptyHeader>
      <EmptyContent>
        <Button variant="outline" onClick={() => void router.invalidate()}>
          Try again
        </Button>
      </EmptyContent>
    </Empty>
  )
}
