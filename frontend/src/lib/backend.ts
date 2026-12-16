import { createIsomorphicFn, createServerOnlyFn } from "@tanstack/react-start"

// Headers passed through in each direction. Everything else (host, cookies,
// hop-by-hop, content-length/encoding) is left for fetch to set.
const REQUEST_HEADERS = ["accept", "content-type", "last-event-id"]
const RESPONSE_HEADERS = [
  "content-type",
  "cache-control",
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
        // Required by Node to send a streaming request body.
        ...(hasBody ? { duplex: "half" } : {}),
      })
    } catch {
      return Response.json({ detail: "Backend unreachable" }, { status: 502 })
    }
    return new Response(upstream.body, {
      status: upstream.status,
      headers: pick(upstream.headers, RESPONSE_HEADERS),
    })
  }
)

/**
 * `fetch` for `/api/...` paths that works in loaders: the browser goes
 * through the `/api/$` route; on the server the proxy runs in-process, so
 * SSR needs no request to its own origin.
 */
export const apiFetch = createIsomorphicFn()
  .server((path: string, init?: RequestInit) =>
    proxyToBackend(new Request(new URL(path, "http://internal"), init))
  )
  .client((path: string, init?: RequestInit) => fetch(path, init))
