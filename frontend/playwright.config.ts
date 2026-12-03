import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 240_000,
  expect: {
    timeout: 30_000,
  },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  use: {
    baseURL: "http://localhost:3000",
    viewport: { width: 1440, height: 1024 },
    acceptDownloads: true,
    // Operator credentials must never be captured in request traces or video.
    trace: "off",
    video: "off",
  },
});
