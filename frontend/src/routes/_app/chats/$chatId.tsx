import { Link, createFileRoute, useRouter } from "@tanstack/react-router"
import type {
  ErrorComponentProps,
  NotFoundRouteProps,
} from "@tanstack/react-router"
import { useEffect, useRef, useState } from "react"
import { useChat } from "@ai-sdk/react"
import { CircleAlertIcon, MessageSquareOffIcon } from "lucide-react"
import type { Chat, ChatNotFoundData } from "@/lib/chats"
import { fetchChat } from "@/lib/chats"
import { useActiveChat } from "@/lib/active-chat"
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
  const chat = useActiveChat().getChat(data.id, data.messages)
  const { setMessages, status, resumeStream } = useChat({ chat })
  const busy = status === "submitted" || status === "streaming"

  // A run this tab is not streaming (another tab, a reload mid-reply, or a
  // stream that was cut): never rejoined on its own. The user reconnects,
  // which replays the reply from the start (GET /api/chats/{id}/stream).
  // `stale`: the loader data from before the last stream ended or the last
  // reconnect; every stream end reloads the chat (active-chat.tsx), so until
  // that lands, whether the run is still going is unknown.
  const [stale, setStale] = useState<typeof data | null>(null)
  // This page has streamed or tried to: a run still going is then a lost
  // connection, not one found on load.
  const [lost, setLost] = useState(false)
  const latest = useRef(data)
  latest.current = data
  const wasBusy = useRef(false)
  useEffect(() => {
    if (busy) {
      wasBusy.current = true
      setLost(true)
    } else if (wasBusy.current) {
      wasBusy.current = false
      setStale(latest.current)
    }
  }, [busy])
  const run =
    busy || data.active_run_id === null
      ? undefined
      : {
          lost,
          onReconnect:
            stale === data
              ? undefined
              : () => {
                  setStale(data)
                  setLost(true)
                  void resumeStream()
                },
        }
  // The chat keeps its own messages once created: take the saved ones
  // whenever the loader reloads, unless a reply is streaming.
  const synced = useRef(data.messages)
  useEffect(() => {
    if (busy || synced.current === data.messages) return
    synced.current = data.messages
    setMessages(data.messages)
  }, [busy, data.messages, setMessages])

  return <ChatView chat={chat} data={data} run={run} />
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
