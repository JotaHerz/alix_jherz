import { expect, test } from "@playwright/test";

const CORS = { "access-control-allow-origin": "*", "access-control-allow-headers": "content-type" };
const MENSAJE = "Si ese correo tiene datos con nosotros, le enviamos un enlace para confirmar la solicitud.";

for (const viewport of [{ width: 360, height: 640 }, { width: 1366, height: 768 }]) {
  test.describe(`${viewport.width}×${viewport.height}`, () => {
    test.use({ viewport });

    test("se llega desde el pie y se envía la solicitud, sin errores ni desplazamiento horizontal", async ({ page }) => {
      const errores: string[] = [];
      let cuerpo: unknown = null;
      page.on("console", (m) => { if (m.type() === "error") errores.push(m.text()); });
      page.on("pageerror", (e) => errores.push(e.message));
      await page.route("**/publico/derechos", async (r) => {
        if (r.request().method() === "OPTIONS") return r.fulfill({ status: 204, headers: CORS });
        cuerpo = r.request().postDataJSON();
        return r.fulfill({ status: 202, json: { mensaje: MENSAJE }, headers: CORS });
      });

      await page.goto("/");
      await page.locator("footer").getByRole("link", { name: "Sus datos personales" }).click();
      await expect(page).toHaveURL(/\/derechos$/);
      await page.getByLabel("Correo").fill("ana@empresa.co");
      await page.getByLabel("Eliminar mis datos").check();
      await page.getByRole("button", { name: "Enviar la solicitud" }).click();

      await expect(page.getByRole("status")).toHaveText(MENSAJE);
      expect(cuerpo).toEqual({ correo: "ana@empresa.co", tipo: "supresion" });
      expect(errores).toEqual([]);
      const ancho = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(ancho).toBeLessThanOrEqual(0);
      expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
      await page.screenshot({ path: `test-results/derechos-${viewport.width}.png`, fullPage: true });
    });

    test("la página no se indexa", async ({ page }) => {
      await page.goto("/derechos");
      await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);
    });
  });
}
