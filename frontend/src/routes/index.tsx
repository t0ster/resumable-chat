import { useState } from "react"
import { createFileRoute, useNavigate } from "@tanstack/react-router"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Input } from "@/components/ui/input"

export const Route = createFileRoute("/")({ component: Home })

// There is no list-chats endpoint yet, so a chat is opened by its id.
function Home() {
  const navigate = useNavigate()
  const [chatId, setChatId] = useState("")

  return (
    <main className="mx-auto flex min-h-svh max-w-xl items-center p-6">
      <Card className="w-full">
        <CardHeader>
          <CardTitle>Resumable Chat</CardTitle>
          <CardDescription>Open an existing chat by its id.</CardDescription>
        </CardHeader>
        <CardContent>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              const id = chatId.trim()
              if (id)
                void navigate({ to: "/chats/$chatId", params: { chatId: id } })
            }}
          >
            <Input
              aria-label="Chat id"
              placeholder="Chat id (UUID)"
              value={chatId}
              onChange={(e) => setChatId(e.target.value)}
            />
            <Button type="submit" disabled={!chatId.trim()}>
              Open
            </Button>
          </form>
        </CardContent>
      </Card>
    </main>
  )
}
