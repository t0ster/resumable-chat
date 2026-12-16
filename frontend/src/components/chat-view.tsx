import { ClientOnly } from "@tanstack/react-router"
import { useState } from "react"
import { useChat } from "@ai-sdk/react"
import type { Chat as UIChat } from "@ai-sdk/react"
import { isDynamicToolUIPart, isReasoningUIPart, isTextUIPart } from "ai"
import type { DynamicToolUIPart, ReasoningUIPart, UIMessage } from "ai"
import { Streamdown } from "streamdown"
import {
  ArrowUpIcon,
  BrainIcon,
  CircleAlertIcon,
  WrenchIcon,
} from "lucide-react"
import type { Chat } from "@/lib/chats"
import { Bubble, BubbleContent } from "@/components/ui/bubble"
import { Button } from "@/components/ui/button"
import { CodeBlock, CodeBlockContent } from "@/components/ui/code-block"
import { Empty, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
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

/** Same text as the backend's for a run it interrupted (ui_stream.py). */
const INTERRUPTED_TEXT = "The reply was interrupted."

/**
 * A run this tab is not streaming. `lost`: this tab's stream of it was cut
 * (else it was found on load). `onReconnect` rejoins it; unset while the
 * chat reloads and it is not known yet whether the run is still going.
 */
export type ActiveRun = { lost: boolean; onReconnect?: () => void }

/**
 * Messages and composer for one chat. While `run` is set, sending and Retry
 * are off: the backend would refuse a message during a run (409).
 */
export function ChatView({
  chat,
  data,
  title,
  run,
}: {
  chat: UIChat<UIMessage>
  data?: Chat
  title?: string
  run?: ActiveRun
}) {
  const { messages, sendMessage, regenerate, status, error } = useChat({
    chat,
  })
  const busy = status === "submitted" || status === "streaming"
  // A user message with no reply and nothing generating one: its run ended
  // without saving a reply (interrupted, seen after a reload or after the
  // stream was cut off).
  const unanswered =
    status === "ready" && !run && messages.at(-1)?.role === "user"

  return (
    <ChatLayout
      chat={data}
      title={title}
      composer={
        <Composer
          disabled={busy || run !== undefined}
          onSend={(text) => void sendMessage({ text })}
        />
      }
    >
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
              {status === "submitted" && (
                <MessageScrollerItem messageId="pending-reply">
                  <TraceLine status="running">
                    <TraceTitle>Generating a reply</TraceTitle>
                  </TraceLine>
                </MessageScrollerItem>
              )}
              {run?.onReconnect && (
                <MessageScrollerItem messageId="active-run">
                  <RunNotice lost={run.lost} onReconnect={run.onReconnect} />
                </MessageScrollerItem>
              )}
              {((status === "error" && !run) || unanswered) && (
                <MessageScrollerItem messageId="reply-error">
                  <ReplyError
                    message={unanswered ? INTERRUPTED_TEXT : error?.message}
                    onRetry={() => void regenerate()}
                  />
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

export function ChatLayout({
  chat,
  title,
  composer = <Composer disabled />,
  children,
}: {
  chat?: Chat
  /** Shown when there is no `chat` (a new chat); else a skeleton. */
  title?: string
  composer?: React.ReactNode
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
              {chat
                ? (chat.title ?? "Untitled chat")
                : (title ?? <Skeleton className="h-5 w-48" />)}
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
      {composer}
    </div>
  )
}

/** Message input: Enter sends, Shift+Enter adds a line. */
function Composer({
  disabled = false,
  onSend,
}: {
  disabled?: boolean
  onSend?: (text: string) => void
}) {
  const [text, setText] = useState("")
  const canSend = !disabled && onSend !== undefined && text.trim() !== ""

  function send() {
    if (!canSend) return
    onSend(text.trim())
    setText("")
  }

  return (
    <form
      className="mx-auto w-full max-w-3xl p-4"
      onSubmit={(e) => {
        e.preventDefault()
        send()
      }}
    >
      <InputGroup>
        <InputGroupTextarea
          aria-label="Message"
          placeholder="Send a message"
          value={text}
          disabled={onSend === undefined}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault()
              send()
            }
          }}
        />
        <InputGroupAddon align="block-end">
          <InputGroupButton
            type="submit"
            variant="default"
            size="icon-sm"
            className="ml-auto rounded-full"
            disabled={!canSend}
            aria-label="Send"
          >
            <ArrowUpIcon />
          </InputGroupButton>
        </InputGroupAddon>
      </InputGroup>
    </form>
  )
}

function RunNotice({
  lost,
  onReconnect,
}: {
  lost: boolean
  onReconnect: () => void
}) {
  return (
    <div className="flex items-center gap-2 text-sm text-muted-foreground">
      <span className="min-w-0 flex-1">
        {lost
          ? "Connection lost. The reply is still being generated."
          : "A reply is being generated."}
      </span>
      <Button variant="outline" size="sm" onClick={onReconnect}>
        Reconnect
      </Button>
    </div>
  )
}

function ReplyError({
  message,
  onRetry,
}: {
  message?: string
  onRetry: () => void
}) {
  return (
    <div className="flex items-center gap-2 text-sm text-destructive">
      <CircleAlertIcon className="size-4 shrink-0" />
      <span className="min-w-0 flex-1">
        {message || "The reply could not be generated."}
      </span>
      <Button variant="outline" size="sm" onClick={onRetry}>
        Retry
      </Button>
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
