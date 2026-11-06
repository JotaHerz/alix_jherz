import { defineConfig } from "@playwright/test";

// Flujo completo de T19 contra la API y Postgres reales, con correo falso. Va aparte de `npm test` porque necesita Docker:
// `docker compose up -d db` y luego `npm run test:flujo`. Puerto de la base: DATABASE_URL (por defecto, el 5433 de este equipo).
const API = "http://localhost:8010";
const LANDING = "http://localhost:4323";
const PYTHON = process.env.ALIX_PYTHON ?? ".venv\\Scripts\\python";

export default defineConfig({
  testDir: "./e2e-flujo",
  workers: 1, // comparten la base y la bandeja de correo falsa
  reporter: "line",
  timeout: 90_000,
  use: { baseURL: LANDING },
  webServer: [
    {
      command: `${PYTHON} tests/servidor_e2e.py`,
      cwd: "../../backend",
      url: `${API}/publico/salud`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: { ALIX_E2E_LANDING: LANDING, ALIX_E2E_PUERTO_API: "8010" },
    },
    {
      command: "npm run build && npm run preview -- --port 4323",
      url: LANDING,
      reuseExistingServer: false,
      timeout: 120_000,
      env: { PUBLIC_ALIX_API: API, PUBLIC_TURNSTILE_SITE_KEY: "sitio-de-prueba" },
    },
  ],
});
