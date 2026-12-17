// Sign-in is Google OAuth handled by the backend: this link starts it, and
// the callback sets an HttpOnly session cookie and redirects to "/".
export const SIGN_IN_URL = "/api/oauth/google/login"

/** An API request was refused for want of a (valid) session. */
export class UnauthorizedError extends Error {
  constructor() {
    super("Not signed in")
  }
}

/** Reload the app at "/", which shows the sign-in page when signed out. */
export function goToSignIn() {
  window.location.assign("/")
}

export async function signOut() {
  await fetch("/api/logout", { method: "POST" })
  goToSignIn()
}

const SIGN_IN_ERRORS: Record<string, string> = {
  google_sign_in_failed: "Google sign-in failed. Please try again.",
  email_not_verified: "Your Google account's email address isn't verified.",
}

/** The message for the backend's `/?error=...` after a failed sign-in. */
export function signInErrorMessage(error: unknown): string | null {
  if (typeof error !== "string" || !error) return null
  return SIGN_IN_ERRORS[error] ?? "Sign-in failed. Please try again."
}
