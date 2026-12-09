import { createFileRoute } from "@tanstack/react-router"
import { proxyToBackend } from "@/lib/backend"

// Every /api/* request goes to the backend's /api/v1/*.
export const Route = createFileRoute("/api/$")({
  server: {
    handlers: {
      GET: ({ request }) => proxyToBackend(request),
      POST: ({ request }) => proxyToBackend(request),
      PUT: ({ request }) => proxyToBackend(request),
      PATCH: ({ request }) => proxyToBackend(request),
      DELETE: ({ request }) => proxyToBackend(request),
    },
  },
})
