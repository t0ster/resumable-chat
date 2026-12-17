import { expect, test as setup } from "@playwright/test"
import { USER_STATE } from "./auth"

setup("sign in as the e2e user", async ({ request }) => {
  // Dev-only: the session cookie the Google callback would set.
  const res = await request.post("/api/private/login", {
    data: { email: "e2e@example.com", full_name: "E2E" },
  })
  expect(res.ok()).toBe(true)
  await request.storageState({ path: USER_STATE })
})
