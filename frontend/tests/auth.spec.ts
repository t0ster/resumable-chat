import { expect, test } from "@playwright/test"
import { GOOGLE_USER } from "./auth"

test.describe("signed out", () => {
  test.use({ storageState: { cookies: [], origins: [] } })

  test("shows the sign-in page", async ({ page }) => {
    await page.goto(`/chats/${crypto.randomUUID()}`)

    await expect(page).toHaveURL("/")
    await expect(
      page.getByRole("link", { name: "Sign in with Google" })
    ).toBeVisible()
  })

  test("signs in with Google", async ({ page }) => {
    await page.goto("/")
    await page.getByRole("link", { name: "Sign in with Google" }).click()
    // The mock provider's login page.
    await page.getByLabel("Subject").fill(GOOGLE_USER.sub)
    await page.getByRole("button", { name: "Authorize", exact: true }).click()

    await expect(page).toHaveURL("/")
    await expect(page.getByRole("link", { name: "New chat" })).toBeVisible()
    // A new user: none of the e2e user's chats.
    await expect(page.getByText("No chats yet")).toBeVisible()
  })

  test("shows why sign-in failed", async ({ page }) => {
    await page.goto("/")
    await page.getByRole("link", { name: "Sign in with Google" }).click()
    await page.getByRole("button", { name: "Deny" }).click()

    await expect(page).toHaveURL("/?error=google_sign_in_failed")
    await expect(page.getByText("Google sign-in failed")).toBeVisible()
  })
})

test("signs out", async ({ page }) => {
  await page.goto("/")
  await page.getByRole("button", { name: "Sign out" }).click()

  await expect(
    page.getByRole("link", { name: "Sign in with Google" })
  ).toBeVisible()
  await page.reload()
  await expect(
    page.getByRole("link", { name: "Sign in with Google" })
  ).toBeVisible()
})
