import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
      "server-only": fileURLToPath(new URL("./tests/unit/server-only.ts", import.meta.url)),
    },
  },
  test: {
    environment: "jsdom",
    include: ["tests/unit/**/*.test.{ts,tsx}"],
    setupFiles: ["tests/unit/setup.ts"],
    css: false,
    // A test waits up to 5 s per step (tests/unit/setup.ts, asyncUtilTimeout) and some take several steps
    // over the full settings page (RB-38 "writes a key once": six waits). With the default 5 s per test, one
    // slow render on a loaded runner ended the whole test before any wait could fail on a real miss.
    testTimeout: 30000,
  },
});
