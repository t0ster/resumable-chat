import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react"
import { Chat as UIChat } from "@ai-sdk/react"
import { DefaultChatTransport } from "ai"
import type { UIMessage } from "ai"
import { useRouter } from "@tanstack/react-router"
import { goToSignIn } from "@/lib/auth"

type ActiveChatContextValue = {
  /**
   * The open chat's state. It lives in the layout, not the page, so a reply
   * keeps streaming when the page changes (new chat → its own URL).
   * Returns the current instance for the same id, else starts one from
   * `messages`.
   */
  getChat: (
    id: string,
    messages: Array<UIMessage>,
    options?: { isNew?: boolean }
  ) => UIChat<UIMessage>
  /** Bumped when a chat changed (a message was sent, a reply ended). */
  chatsVersion: number
}

const ActiveChatContext = createContext<ActiveChatContextValue | null>(null)

/**
 * How a chat's stream (a send or a reconnect) ended. Nothing reloads the
 * chat afterwards: the messages useChat built are the truth.
 * - `finished`: the reply is complete (a `finish` part with finishReason).
 * - `failed`: the run ended without a reply (an `error` part), or the
 *   backend refused the request: useChat shows the error, with Retry.
 * - `lost`: the connection went (no `finish`, a network error, a 5xx), or
 *   the chat has a run in progress (409): whether it is still going is not
 *   known until a reconnect.
 * - `gone`: a reconnect found no run in progress (204).
 */
export type StreamEnd = "finished" | "failed" | "lost" | "gone"

const endListeners = new WeakMap<
  UIChat<UIMessage>,
  Set<(end: StreamEnd) => void>
>()

function emitEnd(chat: UIChat<UIMessage>, end: StreamEnd) {
  for (const listener of endListeners.get(chat) ?? []) listener(end)
}

/** Calls `onEnd` each time one of the chat's streams ends. */
export function useStreamEnd(
  chat: UIChat<UIMessage>,
  onEnd: (end: StreamEnd) => void
) {
  const latest = useRef(onEnd)
  latest.current = onEnd
  useEffect(() => {
    const listener = (end: StreamEnd) => latest.current(end)
    const listeners = endListeners.get(chat) ?? new Set()
    endListeners.set(chat, listeners)
    listeners.add(listener)
    return () => void listeners.delete(listener)
  }, [chat])
}

function errorEnd(error: Error): StreamEnd {
  if ("statusCode" in error && typeof error.statusCode === "number") {
    const status = error.statusCode
    return status >= 500 || status === 409 ? "lost" : "failed"
  }
  // fetch's network errors; an `error` part in the stream is a plain Error.
  return error instanceof TypeError ? "lost" : "failed"
}

export function ActiveChatProvider({
  children,
}: {
  children: React.ReactNode
}) {
  const router = useRouter()
  const current = useRef<UIChat<UIMessage> | null>(null)
  const [chatsVersion, setChatsVersion] = useState(0)

  const getChat = useCallback<ActiveChatContextValue["getChat"]>(
    (id, messages, { isNew = false } = {}) => {
      if (current.current?.id === id) return current.current
      const chat: UIChat<UIMessage> = new UIChat<UIMessage>({
        id,
        messages,
        transport: new DefaultChatTransport({
          // POST /api/chats sends; resumeStream (on open, or Reconnect) rejoins a run in
          // progress at GET /api/chats/{id}/stream.
          api: "/api/chats",
          // The backend has the history: send only the new message. Retry
          // (regenerate) resends the last user message with its id, and the
          // backend's thread replaces it rather than adding another.
          prepareSendMessagesRequest: (request) => ({
            body: { id: request.id, messages: request.messages.slice(-1) },
          }),
          fetch: async (input, init) => {
            const response = await fetch(input, init)
            if (response.status === 401) goToSignIn()
            if (init?.method === "GET") {
              // Reconnect: 204 means the run has ended (useChat just stops).
              if (response.status === 204) emitEnd(chat, "gone")
              return response
            }
            if (response.ok) {
              // The backend has created the chat (or bumped updated_at).
              setChatsVersion((v) => v + 1)
              if (
                isNew &&
                current.current === chat &&
                router.state.location.pathname === "/chats/new"
              ) {
                void router.navigate({
                  to: "/chats/$chatId",
                  params: { chatId: id },
                  replace: true,
                })
              }
            }
            return response
          },
        }),
        onFinish: ({ finishReason, isError }) => {
          // Errors were reported by onError (called first).
          if (isError) return
          if (finishReason === undefined) return emitEnd(chat, "lost")
          // The backend bumped the chat's updated_at.
          setChatsVersion((v) => v + 1)
          emitEnd(chat, "finished")
        },
        // Also for requests that fail before streaming (no onFinish then).
        onError: (error) => {
          const end = errorEnd(error)
          if (end === "failed") setChatsVersion((v) => v + 1)
          emitEnd(chat, end)
        },
      })
      current.current = chat
      return chat
    },
    [router]
  )

  const value = useMemo(
    () => ({ getChat, chatsVersion }),
    [getChat, chatsVersion]
  )
  return (
    <ActiveChatContext.Provider value={value}>
      {children}
    </ActiveChatContext.Provider>
  )
}

export function useActiveChat() {
  const context = useContext(ActiveChatContext)
  if (!context) {
    throw new Error("useActiveChat must be used within ActiveChatProvider")
  }
  return context
}
