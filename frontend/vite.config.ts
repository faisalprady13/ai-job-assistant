/// <reference types="vitest/config" />
import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Builds into the Python package; jobbot/web.py serves it on http://localhost:8787.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  build: { outDir: "../jobbot/web/dist", emptyOutDir: true },
  server: {
    // `npm run dev` + `JOBBOT_DEV=1 python -m jobbot.web`: the API stays on :8787
    proxy: { "/api": { target: "http://localhost:8787", changeOrigin: true } },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    css: false,
  },
});
