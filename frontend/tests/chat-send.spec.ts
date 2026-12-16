import { expect, test } from "@playwright/test"
import type { Page } from "@playwright/test"
import { createChat, interruptRun, uniquePrefix } from "./utils"

// The e2e backend runs the fake echo model (LLM_MODEL=echo,
// backend/app/agent/echo_model.py): it replies "Echo: <message>" word by
// word; "[think]" adds a reasoning block, "[fail-once]" fails the first try.

async function send(page: Page, text: string) {
  const input = page.getByRole("textbox", { name: "Message" })
  await input.fill(text)
  await input.press("Enter")
  await expect(input).toHaveValue("")
}

test("sends a message and shows the streamed reply", async ({
  page,
  request,
}) => {
  const chat = await createChat(request, { title: uniquePrefix() })
  await page.goto(`/chats/${chat.id}`)

  await send(page, "Hi there")

  await expect(page.getByText("Hi there", { exact: true })).toBeVisible()
  await expect(page.getByText("Echo: Hi there")).toBeVisible()
  // Saved: the turn is still there after a reload.
  await page.reload()
  await expect(page.getByText("Hi there", { exact: true })).toBeVisible()
  await expect(page.getByText("Echo: Hi there")).toBeVisible()
})

test("shows the model's reasoning", async ({ page, request }) => {
  const chat = await createChat(request, { title: uniquePrefix() })
  await page.goto(`/chats/${chat.id}`)

  await send(page, "[think] Hi")

  await expect(page.getByText("Echo: [think] Hi")).toBeVisible()
  await page.getByRole("button", { name: "Thought" }).click()
  await expect(page.getByText("Thinking about: [think] Hi")).toBeVisible()
})

test("shows a failed reply with a retry", async ({ page, request }) => {
  const chat = await createChat(request, { title: uniquePrefix() })
  await page.goto(`/chats/${chat.id}`)

  await send(page, "[fail-once] Hi")

  await expect(page.getByText("An error occurred.")).toBeVisible()
  await page.getByRole("button", { name: "Retry" }).click()
  await expect(page.getByText("Echo: [fail-once] Hi")).toBeVisible()
  await expect(page.getByText("An error occurred.")).toBeHidden()
  // The retry resent the same message instead of adding another.
  await expect(page.getByText("[fail-once] Hi", { exact: true })).toHaveCount(1)
  await page.reload()
  await expect(page.getByText("[fail-once] Hi", { exact: true })).toHaveCount(1)
  await expect(page.getByText("Echo: [fail-once] Hi")).toBeVisible()
})

// Long enough (word by word) to interrupt mid-reply.
const LONG_MESSAGE = `Tell me ${"more and ".repeat(30)}more`

test("shows an interrupted reply with a retry", async ({ page, request }) => {
  const chat = await createChat(request, { title: uniquePrefix() })
  await page.goto(`/chats/${chat.id}`)

  await send(page, LONG_MESSAGE)
  // Mid-reply, the worker is cancelled as a shutdown would.
  await expect(page.getByText("Echo: Tell me")).toBeVisible()
  await interruptRun(request, chat.id)

  await expect(page.getByText("The reply was interrupted.")).toBeVisible()
  // Not saved: after a reload it shows the same way.
  await page.reload()
  await expect(page.getByText("The reply was interrupted.")).toBeVisible()
  await page.getByRole("button", { name: "Retry" }).click()
  await expect(page.getByText(`Echo: ${LONG_MESSAGE}`)).toBeVisible()
  await expect(page.getByText("The reply was interrupted.")).toBeHidden()
  await page.reload()
  await expect(page.getByText(LONG_MESSAGE, { exact: true })).toHaveCount(1)
  await expect(page.getByText(`Echo: ${LONG_MESSAGE}`)).toBeVisible()
})

test("recovers a reply whose stream was cut off", async ({ page, request }) => {
  const chat = await createChat(request, { title: uniquePrefix() })
  await page.goto(`/chats/${chat.id}`)
  // The connection drops mid-reply (no finish, no error) while the backend
  // goes on to save the reply.
  await page.route("**/api/chats", async (route) => {
    // Only the send: GET /api/chats (the chat list) passes through.
    if (route.request().method() !== "POST") return route.fallback()
    const response = await route.fetch()
    const body = await response.text()
    const cut = body.indexOf('"type": "text-delta"')
    await route.fulfill({
      response,
      body: body.slice(0, body.indexOf("\n\n", cut) + 2),
    })
  })

  await send(page, "Cut off")

  await expect(page.getByText("Echo: Cut off")).toBeVisible()
  await expect(page.getByText("Cut off", { exact: true })).toHaveCount(1)
  await expect(page.getByRole("button", { name: "Retry" })).toBeHidden()
})

test("rejoins a reply after a reload", async ({ page, request }) => {
  const chat = await createChat(request, { title: uniquePrefix() })
  await page.goto(`/chats/${chat.id}`)

  await send(page, LONG_MESSAGE)
  await expect(page.getByText("Echo: Tell me")).toBeVisible() // mid-reply

  // Reload while the backend is still generating: the page rejoins the run.
  const rejoin = page.waitForResponse(
    (r) =>
      r.url().endsWith(`/api/chats/${chat.id}/stream`) && r.status() === 200
  )
  await page.reload()
  await rejoin

  // The reply finishes in place, once, with no error or Retry.
  await expect(page.getByText(`Echo: ${LONG_MESSAGE}`)).toBeVisible()
  await expect(page.getByText(`Echo: ${LONG_MESSAGE}`)).toHaveCount(1)
  await expect(page.getByRole("button", { name: "Retry" })).toBeHidden()
})

test("starts a new chat", async ({ page }) => {
  await page.goto("/")
  await page.getByRole("link", { name: "New chat" }).click()
  await expect(page).toHaveURL("/chats/new")

  const text = `${uniquePrefix()} first message`
  await send(page, text)

  // The chat now exists: the page moves to its URL and the reply keeps
  // streaming there.
  await expect(page).toHaveURL(/\/chats\/[0-9a-f-]{36}$/)
  await expect(page.getByText(`Echo: ${text}`)).toBeVisible()
  const chatId = new URL(page.url()).pathname.split("/").at(-1)
  await expect(
    page.locator(`[data-sidebar="sidebar"] a[href="/chats/${chatId}"]`)
  ).toBeVisible()
  await page.reload()
  await expect(page.getByText(`Echo: ${text}`)).toBeVisible()
})
