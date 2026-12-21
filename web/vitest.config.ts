import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// Unit tests for the browser-side logic (run reducer, replay player, labels). UI flows are Playwright.
export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL(".", import.meta.url)) } },
  test: { environment: "node", include: ["lib/**/*.test.ts"] },
});
