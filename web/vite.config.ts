import { defineConfig } from "vitest/config";
export default defineConfig({
  server: {
    proxy: {
      "/api/": {
        target: process.env.DESKBUDDY_DEV_API || "http://127.0.0.1:8000",
        rewrite: (path) => path.slice(4),
      },
    },
  },
  test: { include: ["src/**/*.test.ts"] },
});
