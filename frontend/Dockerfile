FROM node:24-slim AS build

RUN npm install -g bun@1.4.4

WORKDIR /app/frontend

COPY package.json bun.lock ./
RUN bun install --frozen-lockfile

COPY . .
RUN bunx vite build

# Nitro's .output is self-contained: no node_modules needed at runtime.
FROM node:24-slim

WORKDIR /app
COPY --from=build /app/frontend/.output ./.output

ENV NODE_ENV=production PORT=3000
EXPOSE 3000
# BACKEND_URL is read at runtime (server only).
CMD ["node", ".output/server/index.mjs"]
