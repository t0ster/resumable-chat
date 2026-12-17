import { useEffect, useState } from "react"
import { CircleAlertIcon, LogOutIcon, SquarePenIcon } from "lucide-react"
import {
  Link,
  Outlet,
  createFileRoute,
  useLocation,
  useParams,
} from "@tanstack/react-router"
import type { ChatList } from "@/lib/chats"
import { fetchChats } from "@/lib/chats"
import { ActiveChatProvider, useActiveChat } from "@/lib/active-chat"
import {
  SIGN_IN_URL,
  UnauthorizedError,
  goToSignIn,
  signInErrorMessage,
  signOut,
} from "@/lib/auth"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  useSidebar,
} from "@/components/ui/sidebar"
import { TooltipProvider } from "@/components/ui/tooltip"

// Layout for every page with the chat list in a sidebar; signed out, every
// page is the sign-in page instead.
export const Route = createFileRoute("/_app")({
  loader: async () => {
    try {
      return { firstPage: await fetchChats() }
    } catch (e) {
      if (e instanceof UnauthorizedError) return { firstPage: null }
      throw e
    }
  },
  // Load once: a reload would drop the pages loaded with "Load more".
  shouldReload: false,
  component: AppLayout,
})

function AppLayout() {
  const { firstPage } = Route.useLoaderData()
  if (!firstPage) return <SignIn />
  return (
    <TooltipProvider>
      <SidebarProvider>
        <ActiveChatProvider>
          <ChatSidebar firstPage={firstPage} />
          <SidebarInset className="min-w-0">
            <Outlet />
          </SidebarInset>
        </ActiveChatProvider>
      </SidebarProvider>
    </TooltipProvider>
  )
}

function SignIn() {
  // Set by the backend's OAuth callback when sign-in fails.
  const error = signInErrorMessage(
    useLocation({ select: (l) => (l.search as Record<string, unknown>).error })
  )
  return (
    <main className="flex min-h-svh items-center justify-center p-4">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>Resumable Chat</CardTitle>
          <CardDescription>Sign in to see your chats.</CardDescription>
        </CardHeader>
        {error && (
          <CardContent>
            <Alert variant="destructive">
              <CircleAlertIcon />
              <AlertTitle>Couldn&apos;t sign you in</AlertTitle>
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          </CardContent>
        )}
        <CardFooter>
          <Button asChild className="w-full">
            {/* A full page load: the backend redirects to Google. */}
            <a href={SIGN_IN_URL}>Sign in with Google</a>
          </Button>
        </CardFooter>
      </Card>
    </main>
  )
}

function ChatSidebar({ firstPage }: { firstPage: ChatList }) {
  const { chatId } = useParams({ strict: false })
  const { chatsVersion } = useActiveChat()
  const { chats, hasMore, loading, error, loadMore } = useChatList(
    firstPage,
    chatsVersion
  )
  // On mobile the sidebar is a sheet over the page: close it once a chat opens.
  const { setOpenMobile } = useSidebar()

  return (
    <Sidebar>
      <SidebarHeader>
        <Link to="/" className="px-2 py-1 font-medium">
          Resumable Chat
        </Link>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton asChild>
              <Link to="/chats/new" onClick={() => setOpenMobile(false)}>
                <SquarePenIcon />
                <span>New chat</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupLabel>Chats</SidebarGroupLabel>
          <SidebarGroupContent>
            {chats.length === 0 && (
              <p className="px-2 text-sm text-muted-foreground">No chats yet</p>
            )}
            <SidebarMenu>
              {chats.map((chat) => (
                <SidebarMenuItem key={chat.id}>
                  <SidebarMenuButton asChild isActive={chat.id === chatId}>
                    <Link
                      to="/chats/$chatId"
                      params={{ chatId: chat.id }}
                      onClick={() => setOpenMobile(false)}
                    >
                      <span className="truncate">
                        {chat.title ?? "Untitled chat"}
                      </span>
                    </Link>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
            {error && (
              <p className="px-2 pt-2 text-sm text-destructive">{error}</p>
            )}
            {hasMore && (
              <Button
                variant="ghost"
                size="sm"
                className="mt-2 w-full"
                disabled={loading}
                onClick={() => void loadMore()}
              >
                {loading ? "Loading…" : "Load more"}
              </Button>
            )}
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton onClick={() => void signOut()}>
              <LogOutIcon />
              <span>Sign out</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
    </Sidebar>
  )
}

/**
 * Chats from the first page plus any loaded since by following `next_cursor`.
 * When `version` changes (a chat was created or updated), the first page is
 * fetched again and put on top, so the list stays most recent first.
 */
function useChatList(firstPage: ChatList, version: number) {
  const [chats, setChats] = useState(firstPage.data)
  const [cursor, setCursor] = useState(firstPage.next_cursor)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (version === 0) return
    let cancelled = false
    fetchChats()
      .then((page) => {
        if (!cancelled) setChats((prev) => mergeOnTop(page.data, prev))
      })
      .catch((e: unknown) => {
        if (e instanceof UnauthorizedError) goToSignIn()
        // Any other failed refresh keeps the list as it was.
      })
    return () => {
      cancelled = true
    }
  }, [version])

  async function loadMore() {
    if (!cursor || loading) return
    setLoading(true)
    setError(null)
    try {
      const page = await fetchChats(cursor)
      // A chat moved to the top since may come again: keep the top copy.
      setChats((prev) => mergeOnTop(prev, page.data))
      setCursor(page.next_cursor)
    } catch (e) {
      if (e instanceof UnauthorizedError) return goToSignIn()
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  return { chats, hasMore: cursor !== null, loading, error, loadMore }
}

/** `top`, then the chats of `rest` not in it. */
function mergeOnTop(top: ChatList["data"], rest: ChatList["data"]) {
  const ids = new Set(top.map((chat) => chat.id))
  return [...top, ...rest.filter((chat) => !ids.has(chat.id))]
}
