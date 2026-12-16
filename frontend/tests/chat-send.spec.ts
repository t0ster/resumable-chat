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
  const chatLoads = countChatLoads(page, chat.id)

  await send(page, "Hi there")

  await expect(page.getByText("Hi there", { exact: true })).toBeVisible()
  await expect(page.getByText("Echo: Hi there")).toBeVisible()
  // The streamed reply is kept as is: the chat (every message) is not
  // fetched again. Time for a reload, had there been one.
  await page.waitForTimeout(1000)
  expect(chatLoads()).toBe(0)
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

/** Counts from now on the browser's GET /api/chats/{id} (the whole chat). */
function countChatLoads(page: Page, chatId: string): () => number {
  let count = 0
  page.on("request", (r) => {
    if (r.method() === "GET" && r.url().endsWith(`/api/chats/${chatId}`)) {
      count++
    }
  })
  return () => count
}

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

test("reconnects to a reply that ended while the stream was cut", async ({
  page,
  request,
}) => {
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

  // Nothing is fetched on its own, and whether the run goes on is unknown.
  await expect(page.getByText("Connection lost.")).toBeVisible()
  await expect(page.getByRole("button", { name: "Retry" })).toBeHidden()
  await expectSendingDisabled(page)
  // The run has ended: the reconnect gets a 204, then the chat once.
  const chatLoads = countChatLoads(page, chat.id)
  await page.getByRole("button", { name: "Reconnect" }).click()
  await expect(page.getByText("Echo: Cut off")).toBeVisible()
  await expect(page.getByText("Cut off", { exact: true })).toHaveCount(1)
  await expect(page.getByText("Connection lost.")).toBeHidden()
  await expect(page.getByRole("button", { name: "Retry" })).toBeHidden()
  expect(chatLoads()).toBe(1)
})

test("shows an interrupted reply after reconnecting", async ({
  page,
  request,
}) => {
  const chat = await createChat(request, { title: uniquePrefix() })
  await page.goto(`/chats/${chat.id}`)
  await send(page, LONGER_MESSAGE)
  await expect(page.getByText("Echo: Tell me")).toBeVisible()
  await page.reload()
  await expect(page.getByText("A reply is being generated.")).toBeVisible()

  // The run ends without a reply while nobody follows it.
  await interruptRun(request, chat.id)
  await page.getByRole("button", { name: "Reconnect" }).click()

  await expect(page.getByText("The reply was interrupted.")).toBeVisible()
  await page.getByRole("button", { name: "Retry" }).click()
  await expect(page.getByText(`Echo: ${LONGER_MESSAGE}`)).toBeVisible({
    timeout: 15_000,
  })
})

// Long enough to reload and reconnect, more than once, mid-reply.
const LONGER_MESSAGE = `Tell me ${"more and ".repeat(100)}more`

/** Sending is off during a run (the backend would answer 409). */
async function expectSendingDisabled(page: Page) {
  await page.getByRole("textbox", { name: "Message" }).fill("Another one")
  await expect(page.getByRole("button", { name: "Send" })).toBeDisabled()
}

function streamUrl(chatId: string): string {
  return `**/api/chats/${chatId}/stream`
}

test("reconnects to a reply after a reload", async ({ page, request }) => {
  const chat = await createChat(request, { title: uniquePrefix() })
  await page.goto(`/chats/${chat.id}`)
  await send(page, LONGER_MESSAGE)
  await expect(page.getByText("Echo: Tell me")).toBeVisible() // mid-reply

  // Reload while the backend is still generating: nothing rejoins on its own.
  let rejoins = 0
  page.on("request", (r) => {
    if (r.url().endsWith(`/api/chats/${chat.id}/stream`)) rejoins++
  })
  await page.reload()
  await expect(page.getByText("A reply is being generated.")).toBeVisible()
  expect(rejoins).toBe(0)
  await expectSendingDisabled(page)

  // Reconnect replays the reply and follows it to the end, once.
  await page.getByRole("button", { name: "Reconnect" }).click()
  await expect(page.getByText(`Echo: ${LONGER_MESSAGE}`)).toBeVisible({
    timeout: 15_000,
  })
  await expect(page.getByText(`Echo: ${LONGER_MESSAGE}`)).toHaveCount(1)
  await expect(page.getByRole("button", { name: "Reconnect" })).toBeHidden()
  await expect(page.getByRole("button", { name: "Retry" })).toBeHidden()
})

for (const [name, cut] of [
  // The stream ends early, cleanly (no finish).
  [
    "a cut-off reconnect",
    {
      status: 200,
      headers: { "x-vercel-ai-ui-message-stream": "v1" },
      contentType: "text/event-stream",
      body: 'data: {"type": "start"}\n\n',
    },
  ],
  ["a failed reconnect", { status: 502, body: "Bad gateway" }],
] as const) {
  test(`offers to reconnect again after ${name}`, async ({ page, request }) => {
    const chat = await createChat(request, { title: uniquePrefix() })
    await page.goto(`/chats/${chat.id}`)
    await send(page, LONGER_MESSAGE)
    await expect(page.getByText("Echo: Tell me")).toBeVisible()
    await page.reload()

    // The first reconnect is cut while the run goes on.
    await page.route(streamUrl(chat.id), (route) => route.fulfill(cut), {
      times: 1,
    })
    await page.getByRole("button", { name: "Reconnect" }).click()
    await expect(page.getByText("Connection lost.")).toBeVisible()
    await expect(page.getByRole("button", { name: "Retry" })).toBeHidden()
    await expectSendingDisabled(page)

    // The next one gets the whole reply.
    await page.getByRole("button", { name: "Reconnect" }).click()
    await expect(page.getByText(`Echo: ${LONGER_MESSAGE}`)).toBeVisible({
      timeout: 15_000,
    })
    await expect(page.getByText("Connection lost.")).toBeHidden()
  })
}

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
