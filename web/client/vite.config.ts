/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev: Vite on 5173 proxies /api to the FastAPI server on 8000 (web/CLAUDE.md section 4.1).
// Production: `npm run build` writes dist/, which the FastAPI server serves at /.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } },
  },
  build: { outDir: "dist", emptyOutDir: true },
  test: {
    environment: "jsdom",
    include: ["tests/**/*.test.{ts,tsx}"],
    setupFiles: ["tests/setup.ts"],
    restoreMocks: true,
    // tests/tokens.test.ts reads tokens.css as text (`?raw`) to check WCAG contrast; other CSS stays
    // empty in tests.
    css: { include: [/tokens\.css/] },
  },
});
