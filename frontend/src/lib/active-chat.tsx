import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
} from "react"
import { Chat as UIChat } from "@ai-sdk/react"
import { DefaultChatTransport } from "ai"
import type { UIMessage } from "ai"
import { useRouter } from "@tanstack/react-router"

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
          // POST /api/chats sends; resumeStream (Reconnect) rejoins a run in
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
            if (init?.method === "GET") {
              // Rejoin: 204 means the run has ended. Reload the chat for its
              // reply (or Retry if none was saved).
              if (response.status === 204) void router.invalidate()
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
        onFinish: () => {
          setChatsVersion((v) => v + 1)
          // Reload the chat: updated_at, and active_run_id now cleared. A
          // stream that just stopped (connection lost) is replaced by what
          // the backend has: the reply, the run still going, or no reply.
          void router.invalidate()
        },
        // A request that failed before streaming (a rejoin GET's 502, say)
        // ends without onFinish: reload the chat the same way.
        onError: () => void router.invalidate(),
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
