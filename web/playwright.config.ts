import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  workers: 1,
  reporter: "list",
  timeout: 45000,
  use: {
    baseURL: "http://127.0.0.1:15173",
    colorScheme: "dark",
    viewport: { width: 1280, height: 800 },
    launchOptions: {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
    },
  },
  webServer: [
    {
      command:
        '"' +
        (process.env.PYTHON || "python") +
        '" scripts/test_backend.py --mock-provider',
      url: "http://127.0.0.1:18741/health/ready",
      reuseExistingServer: false,
    },
    {
      command: "npm run dev -- --port 15173 --strictPort",
      env: { DESKBUDDY_DEV_API: "http://127.0.0.1:18741" },
      url: "http://127.0.0.1:15173",
      reuseExistingServer: false,
    },
  ],
});
