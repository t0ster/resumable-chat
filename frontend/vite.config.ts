/// <reference types="node" />
import { defineConfig } from "vite"
import { devtools } from "@tanstack/devtools-vite"
import { tanstackStart } from "@tanstack/react-start/plugin/vite"
import { nitro } from "nitro/vite"
import viteReact from "@vitejs/plugin-react"
import tailwindcss from "@tailwindcss/vite"

const config = defineConfig({
  resolve: { tsconfigPaths: true },
  plugins: [
    devtools(),
    tailwindcss(),
    tanstackStart(),
    // Production server: `vite build` emits a Node server to .output/
    // (NITRO_OUTPUT_DIR overrides it, e.g. for the local e2e build).
    nitro({
      output: process.env.NITRO_OUTPUT_DIR
        ? { dir: process.env.NITRO_OUTPUT_DIR }
        : undefined,
    }),
    viteReact(),
  ],
})

export default config
