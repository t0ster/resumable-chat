// Shared by playwright.config.ts and the tests: keep it free of app imports.

/** The e2e user's session cookie, saved by auth.setup.ts. */
export const USER_STATE = "playwright/.auth/user.json"

/** The user the mock OpenID provider signs in as (its ID token claims).
 * Repeated in compose.e2e.yml (oidc service). */
export const GOOGLE_USER = {
  sub: "e2e-google-user",
  email: "e2e-google@example.com",
  email_verified: true,
  name: "E2E Google",
}
