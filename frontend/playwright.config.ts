import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  use: {
    baseURL: process.env.DOCUMIND_WEB_URL ?? "http://127.0.0.1:3000",
    channel: process.env.DOCUMIND_BROWSER_CHANNEL || undefined,
  },
});
