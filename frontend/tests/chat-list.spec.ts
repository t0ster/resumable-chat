import { expect, test } from "@playwright/test"
import type { Page } from "@playwright/test"
import { createChat, uniquePrefix } from "./utils"

function chatLinks(page: Page, prefix: string) {
  return page.locator("[data-sidebar=menu-button]").filter({ hasText: prefix })
}

test("lists chats most recently updated first", async ({ page, request }) => {
  const prefix = uniquePrefix()
  // Far in the future, so they top the list.
  for (const day of [1, 3, 2]) {
    await createChat(request, {
      title: `${prefix} day ${day}`,
      updated_at: new Date(Date.UTC(2099, 0, day)),
    })
  }

  await page.goto("/")

  await expect(chatLinks(page, prefix)).toHaveText([
    `${prefix} day 3`,
    `${prefix} day 2`,
    `${prefix} day 1`,
  ])
})

test("opens a chat from the list", async ({ page, request }) => {
  const chat = await createChat(request, { title: uniquePrefix() })

  await page.goto("/")
  await chatLinks(page, chat.title!).click()

  await expect(page).toHaveURL(`/chats/${chat.id}`)
  await expect(page.getByRole("heading", { name: chat.title! })).toBeVisible()
  await expect(chatLinks(page, chat.title!)).toHaveAttribute(
    "data-active",
    "true"
  )
})

test("loads more pages until the end", async ({ page, request }) => {
  const prefix = uniquePrefix()
  const total = 55 // more than one page (50)
  // Oldest chats, so at least some fall past the first page.
  const titles: Array<string> = []
  for (let i = 0; i < total; i++) {
    const title = `${prefix} ${String(i).padStart(2, "0")}`
    titles.push(title)
    await createChat(request, {
      title,
      updated_at: new Date(Date.UTC(2000, 0, 1, 0, i)),
    })
  }

  await page.goto("/")
  const loadMore = page.getByRole("button", { name: "Load more" })
  await expect(loadMore).toBeVisible()
  expect(await chatLinks(page, prefix).count()).toBeLessThan(total)

  while (await loadMore.isVisible()) {
    await loadMore.click()
    await expect(page.getByRole("button", { name: "Loading…" })).toBeHidden()
  }

  // Every chat once, newest first: no gaps or duplicates across pages.
  await expect(chatLinks(page, prefix)).toHaveText([...titles].reverse())
})
