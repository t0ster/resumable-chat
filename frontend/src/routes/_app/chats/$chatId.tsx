import {
  ClientOnly,
  Link,
  createFileRoute,
  useRouter,
} from "@tanstack/react-router"
import type {
  ErrorComponentProps,
  NotFoundRouteProps,
} from "@tanstack/react-router"
import { useChat } from "@ai-sdk/react"
import { isDynamicToolUIPart, isReasoningUIPart, isTextUIPart } from "ai"
import type { DynamicToolUIPart, ReasoningUIPart, UIMessage } from "ai"
import { Streamdown } from "streamdown"
import {
  ArrowUpIcon,
  BrainIcon,
  CircleAlertIcon,
  MessageSquareOffIcon,
  WrenchIcon,
} from "lucide-react"
import type { Chat, ChatNotFoundData } from "@/lib/chats"
import { fetchChat } from "@/lib/chats"
import { Bubble, BubbleContent } from "@/components/ui/bubble"
import { Button } from "@/components/ui/button"
import { CodeBlock, CodeBlockContent } from "@/components/ui/code-block"
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty"
import {
  InputGroup,
  InputGroupAddon,
  InputGroupButton,
  InputGroupTextarea,
} from "@/components/ui/input-group"
import { Message, MessageContent } from "@/components/ui/message"
import {
  MessageScroller,
  MessageScrollerButton,
  MessageScrollerContent,
  MessageScrollerItem,
  MessageScrollerProvider,
  MessageScrollerViewport,
} from "@/components/ui/message-scroller"
import { SidebarTrigger } from "@/components/ui/sidebar"
import { Skeleton } from "@/components/ui/skeleton"
import {
  TraceCollapsible,
  TraceCollapsibleContent,
  TraceCollapsibleTrigger,
  TraceIcon,
  TraceLine,
  TraceTitle,
} from "@/components/ui/trace"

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
  const chat = Route.useLoaderData()
  // Read-only for now. Later: a transport pointing at the proxied
  // runs/stream endpoints, plus `resume: true` to join `active_run_id`.
  const { messages } = useChat({ id: chat.id, messages: chat.messages })

  return (
    <ChatLayout chat={chat}>
      <MessageScrollerProvider autoScroll>
        <MessageScroller className="min-h-0 flex-1">
          <MessageScrollerViewport>
            <MessageScrollerContent className="mx-auto w-full max-w-3xl p-4">
              {messages.length === 0 && (
                <Empty>
                  <EmptyHeader>
                    <EmptyTitle>No messages yet</EmptyTitle>
                  </EmptyHeader>
                </Empty>
              )}
              {messages.map((message) => (
                <MessageScrollerItem
                  key={message.id}
                  messageId={message.id}
                  scrollAnchor={message.role === "user"}
                >
                  <ChatMessage message={message} />
                </MessageScrollerItem>
              ))}
              {chat.active_run_id && (
                <MessageScrollerItem messageId={chat.active_run_id}>
                  <TraceLine status="running">
                    <TraceTitle>Generating a reply</TraceTitle>
                  </TraceLine>
                </MessageScrollerItem>
              )}
            </MessageScrollerContent>
          </MessageScrollerViewport>
          <MessageScrollerButton />
        </MessageScroller>
      </MessageScrollerProvider>
    </ChatLayout>
  )
}

function ChatLayout({
  chat,
  children,
}: {
  chat?: Chat
  children: React.ReactNode
}) {
  return (
    <div className="flex h-svh flex-col">
      {/* Trigger pinned left; a same-width spacer on the right keeps the
          title column centred like the messages below. */}
      <header className="flex items-center gap-2 border-b px-2">
        <SidebarTrigger className="shrink-0" />
        <div className="mx-auto w-full max-w-3xl min-w-0 px-2 py-4">
          <div className="min-w-0">
            <h1 className="truncate font-medium">
              {chat ? (
                (chat.title ?? "Untitled chat")
              ) : (
                <Skeleton className="h-5 w-48" />
              )}
            </h1>
            {chat && (
              <p className="text-xs text-muted-foreground">
                Updated{" "}
                {/* Locale/timezone differ between server and browser. */}
                <ClientOnly>
                  <time dateTime={chat.updated_at}>
                    {new Date(chat.updated_at).toLocaleString()}
                  </time>
                </ClientOnly>
              </p>
            )}
          </div>
        </div>
        <div aria-hidden className="size-7 shrink-0" />
      </header>
      {children}
      <form
        className="mx-auto w-full max-w-3xl p-4"
        onSubmit={(e) => e.preventDefault()}
      >
        {/* Disabled until the backend can start runs. */}
        <InputGroup>
          <InputGroupTextarea
            disabled
            aria-label="Message"
            placeholder="Sending messages is not available yet"
          />
          <InputGroupAddon align="block-end">
            <InputGroupButton
              type="submit"
              variant="default"
              size="icon-sm"
              className="ml-auto rounded-full"
              disabled
              aria-label="Send"
            >
              <ArrowUpIcon />
            </InputGroupButton>
          </InputGroupAddon>
        </InputGroup>
      </form>
    </div>
  )
}

function ChatMessage({ message }: { message: UIMessage }) {
  if (message.role === "user") {
    return (
      <Message align="end">
        <MessageContent>
          {message.parts.filter(isTextUIPart).map((part, i) => (
            <Bubble key={i} align="end" variant="muted">
              <BubbleContent className="whitespace-pre-wrap">
                {part.text}
              </BubbleContent>
            </Bubble>
          ))}
        </MessageContent>
      </Message>
    )
  }

  return (
    <Message>
      <MessageContent>
        {message.parts.map((part, i) => {
          if (isTextUIPart(part)) {
            return <Streamdown key={i}>{part.text}</Streamdown>
          }
          if (isReasoningUIPart(part)) {
            return <ReasoningPart key={i} part={part} />
          }
          if (isDynamicToolUIPart(part)) {
            return <ToolPart key={part.toolCallId} part={part} />
          }
          return null
        })}
      </MessageContent>
    </Message>
  )
}

function ReasoningPart({ part }: { part: ReasoningUIPart }) {
  return (
    <TraceCollapsible>
      <TraceCollapsibleTrigger>
        <TraceLine status={part.state === "streaming" ? "running" : undefined}>
          <TraceIcon>
            <BrainIcon />
          </TraceIcon>
          <TraceTitle>
            {part.state === "streaming" ? "Thinking" : "Thought"}
          </TraceTitle>
        </TraceLine>
      </TraceCollapsibleTrigger>
      <TraceCollapsibleContent className="whitespace-pre-wrap">
        {part.text}
      </TraceCollapsibleContent>
    </TraceCollapsible>
  )
}

function ToolPart({ part }: { part: DynamicToolUIPart }) {
  const failed = part.state === "output-error"
  const done = part.state === "output-available"
  return (
    <TraceCollapsible>
      <TraceCollapsibleTrigger>
        <TraceLine status={failed ? "error" : done ? undefined : "running"}>
          <TraceIcon>
            <WrenchIcon />
          </TraceIcon>
          <TraceTitle>
            {failed ? "Failed" : done ? "Called" : "Calling"}{" "}
            <code>{part.toolName}</code>
          </TraceTitle>
        </TraceLine>
      </TraceCollapsibleTrigger>
      <TraceCollapsibleContent className="flex flex-col gap-2">
        <CodeBlock size="sm">
          <CodeBlockContent wrap>
            {JSON.stringify(part.input, null, 2)}
          </CodeBlockContent>
        </CodeBlock>
        {done && (
          <CodeBlock size="sm">
            <CodeBlockContent wrap>
              {JSON.stringify(part.output, null, 2)}
            </CodeBlockContent>
          </CodeBlock>
        )}
        {failed && (
          <CodeBlock size="sm" variant="destructive">
            <CodeBlockContent wrap>{part.errorText}</CodeBlockContent>
          </CodeBlock>
        )}
      </TraceCollapsibleContent>
    </TraceCollapsible>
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
