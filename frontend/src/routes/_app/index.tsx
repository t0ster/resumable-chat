import { createFileRoute } from "@tanstack/react-router"
import { MessagesSquareIcon } from "lucide-react"
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty"
import { SidebarTrigger } from "@/components/ui/sidebar"

export const Route = createFileRoute("/_app/")({ component: Home })

function Home() {
  return (
    <div className="flex min-h-svh flex-col">
      <header className="p-2">
        <SidebarTrigger />
      </header>
      <Empty className="flex-1">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <MessagesSquareIcon />
          </EmptyMedia>
          <EmptyTitle>Resumable Chat</EmptyTitle>
          <EmptyDescription>Pick a chat from the sidebar.</EmptyDescription>
        </EmptyHeader>
      </Empty>
    </div>
  )
}
