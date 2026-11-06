import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  reporter: "line",
  use: { baseURL: "http://localhost:4321" },
  webServer: {
    command: "npm run build && npm run preview",
    url: "http://localhost:4321",
    reuseExistingServer: false,
    timeout: 120_000,
    env: { PUBLIC_TURNSTILE_SITE_KEY: "sitio-de-prueba" },
  },
});
