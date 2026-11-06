import { test } from "@playwright/test";
import { sinViolacionesSerias } from "./axe";

// Las pantallas del cuestionario, el registro y el resultado se revisan dentro de sus propias pruebas.
for (const viewport of [{ width: 360, height: 640 }, { width: 1366, height: 768 }]) {
  test.describe(`${viewport.width}×${viewport.height}`, () => {
    test.use({ viewport });

    for (const ruta of ["/", "/derechos", "/politica-datos", "/no-existe"]) {
      test(`${ruta} no tiene violaciones serias`, async ({ page }) => {
        await page.goto(ruta);
        await page.waitForLoadState("networkidle");
        await sinViolacionesSerias(page);
      });
    }

    test("el formulario de derechos con errores no tiene violaciones serias", async ({ page }) => {
      await page.goto("/derechos");
      await page.getByRole("button", { name: "Enviar la solicitud" }).click();
      await page.getByText("Escriba un correo válido.").waitFor();
      await sinViolacionesSerias(page);
    });
  });
}
