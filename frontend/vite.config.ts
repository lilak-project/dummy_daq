import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

/** Where `npm run dev` should forward /api. */
const BACKEND = process.env.VITE_BACKEND_URL ?? "http://127.0.0.1:8000"

/** The DAQ look's parts (neon_ui), source-aliased like lilak_ui. */
const NEON = new URL("../../neon_ui/src", import.meta.url).pathname
// neon.css takes its font files from the portal kit.
const FONTS = new URL("../../lilak_ui/src/fonts", import.meta.url).pathname

export default defineConfig({
  // Relative asset URLs: behind the portal this is served under /p/<name>/.
  base: "./",
  plugins: [react()],
  resolve: {
    alias: { "@neon": NEON, "@": new URL("./src", import.meta.url).pathname },
    // neon_ui's files would otherwise find React in its own node_modules.
    dedupe: ["react", "react-dom", "uplot"],
  },
  server: {
    host: true,
    fs: { allow: [".", NEON, FONTS] },
    proxy: { "/api": { target: BACKEND, changeOrigin: true } },
  },
  build: { outDir: "dist" },
})
