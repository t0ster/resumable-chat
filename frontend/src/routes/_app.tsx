import { useState } from "react"
import {
  Link,
  Outlet,
  createFileRoute,
  useParams,
} from "@tanstack/react-router"
import type { ChatList } from "@/lib/chats"
import { fetchChats } from "@/lib/chats"
import { Button } from "@/components/ui/button"
import {
  Sidebar,
  SidebarContent,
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

// Layout for every page with the chat list in a sidebar.
export const Route = createFileRoute("/_app")({
  loader: () => fetchChats(),
  // Load once: a reload would drop the pages loaded with "Load more".
  shouldReload: false,
  component: AppLayout,
})

function AppLayout() {
  return (
    <TooltipProvider>
      <SidebarProvider>
        <ChatSidebar />
        <SidebarInset className="min-w-0">
          <Outlet />
        </SidebarInset>
      </SidebarProvider>
    </TooltipProvider>
  )
}

function ChatSidebar() {
  const firstPage = Route.useLoaderData()
  const { chatId } = useParams({ strict: false })
  const { chats, hasMore, loading, error, loadMore } = useChatList(firstPage)
  // On mobile the sidebar is a sheet over the page: close it once a chat opens.
  const { setOpenMobile } = useSidebar()

  return (
    <Sidebar>
      <SidebarHeader>
        <Link to="/" className="px-2 py-1 font-medium">
          Resumable Chat
        </Link>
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
    </Sidebar>
  )
}

/** Chats from the first page plus any loaded since by following `next_cursor`. */
function useChatList(firstPage: ChatList) {
  const [chats, setChats] = useState(firstPage.data)
  const [cursor, setCursor] = useState(firstPage.next_cursor)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function loadMore() {
    if (!cursor || loading) return
    setLoading(true)
    setError(null)
    try {
      const page = await fetchChats(cursor)
      setChats((prev) => [...prev, ...page.data])
      setCursor(page.next_cursor)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  return { chats, hasMore: cursor !== null, loading, error, loadMore }
}
