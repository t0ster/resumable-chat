import { expect, test } from "@playwright/test"
import type { Page } from "@playwright/test"
import { createChat, uniquePrefix } from "./utils"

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
