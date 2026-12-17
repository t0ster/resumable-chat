import { createIsomorphicFn, createServerOnlyFn } from "@tanstack/react-start"
import { getRequestHeader } from "@tanstack/react-start/server"

// Headers passed through in each direction (plus every set-cookie back).
// Everything else (host, hop-by-hop, content-length/encoding) is left for
// fetch to set.
const REQUEST_HEADERS = ["accept", "content-type", "last-event-id", "cookie"]
const RESPONSE_HEADERS = [
  "content-type",
  "cache-control",
  // Redirects (fetched with redirect: "manual") go back to the browser.
  "location",
  // AI SDK UI message streams (POST /chats, GET /chats/{id}/stream).
  "x-vercel-ai-ui-message-stream",
  "x-accel-buffering",
]

function pick(headers: Headers, names: Array<string>): Headers {
  const out = new Headers()
  for (const name of names) {
    const value = headers.get(name)
    if (value !== null) out.set(name, value)
  }
  return out
}

function responseHeaders(upstream: Headers): Headers {
  const out = pick(upstream, RESPONSE_HEADERS)
  // One header per cookie: get("set-cookie") would join them with commas.
  for (const cookie of upstream.getSetCookie()) out.append("set-cookie", cookie)
  return out
}

/**
 * Forwards `/api/<rest>` to `${BACKEND_URL}/api/v1/<rest>` and streams the
 * response back with its status. Used by the `/api/$` server route and,
 * during SSR, called in-process by `apiFetch`.
 */
export const proxyToBackend = createServerOnlyFn(
  async (request: Request): Promise<Response> => {
    const { pathname, search } = new URL(request.url)
    const rest = pathname.replace(/^\/api/, "")
    const target = new URL(`/api/v1${rest}${search}`, process.env.BACKEND_URL)
    const hasBody = request.method !== "GET" && request.method !== "HEAD"

    let upstream: Response
    try {
      upstream = await fetch(target, {
        method: request.method,
        headers: pick(request.headers, REQUEST_HEADERS),
        body: hasBody ? request.body : undefined,
        signal: request.signal,
        // The browser follows redirects itself, with the response's cookies.
        redirect: "manual",
        // Required by Node to send a streaming request body.
        ...(hasBody ? { duplex: "half" } : {}),
      })
    } catch {
      return Response.json({ detail: "Backend unreachable" }, { status: 502 })
    }
    return new Response(upstream.body, {
      status: upstream.status,
      headers: responseHeaders(upstream.headers),
    })
  }
)

/**
 * `fetch` for `/api/...` paths that works in loaders: the browser goes
 * through the `/api/$` route; on the server the proxy runs in-process, so
 * SSR needs no request to its own origin. During SSR it sends the page
 * request's cookies, as the browser would.
 */
export const apiFetch = createIsomorphicFn()
  .server((path: string, init?: RequestInit) => {
    const headers = new Headers(init?.headers)
    const cookie = getRequestHeader("cookie")
    if (cookie && !headers.has("cookie")) headers.set("cookie", cookie)
    return proxyToBackend(
      new Request(new URL(path, "http://internal"), { ...init, headers })
    )
  })
  .client((path: string, init?: RequestInit) => fetch(path, init))
