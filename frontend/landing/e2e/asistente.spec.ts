// T16: el asistente en un navegador real, con la API simulada. El flujo contra la API real se comprueba aparte.
import { expect, type Page, test } from "@playwright/test";

const ENCUESTA = {
  version: 7,
  titulo: "Prueba",
  escala: { "1": "Nada", "2": "Poco", "3": "Algo", "4": "Bastante", "5": "Mucho" },
  secciones: [
    {
      titulo: "Contexto",
      preguntas: [
        { id: "uno", tipo: "seleccion", texto: "¿Pregunta uno?", opciones: [{ id: "a", etiqueta: "Opción A" }, { id: "b", etiqueta: "Opción B" }] },
        { id: "varias", tipo: "multiple", obligatoria: false, max_opciones: 2, texto: "¿Múltiple?", opciones: [{ id: "x", etiqueta: "Equis" }, { id: "y", etiqueta: "Ye" }] },
      ],
    },
    { titulo: "Madurez", preguntas: [{ id: "dos", tipo: "escala", texto: "¿Escala?" }] },
  ],
};
const CORS = { "access-control-allow-origin": "*" };

async function simularApi(page: Page, encuesta: object = ENCUESTA) {
  await page.route("**/publico/encuesta", (r) => r.fulfill({ status: 200, json: encuesta, headers: CORS }));
  await page.route("**/publico/eventos", (r) => r.fulfill({ status: 204, headers: CORS }));
}

for (const viewport of [{ width: 360, height: 640 }, { width: 1366, height: 768 }]) {
  test.describe(`${viewport.width}×${viewport.height}`, () => {
    test.use({ viewport });

    test("se responde de principio a fin, sin errores ni desplazamiento horizontal", async ({ page }) => {
      const errores: string[] = [];
      page.on("console", (m) => { if (m.type() === "error") errores.push(m.text()); });
      page.on("pageerror", (e) => errores.push(e.message));
      await simularApi(page);
      await page.goto("/diagnostico");

      await page.getByRole("button", { name: "Continuar" }).click();
      await expect(page.getByText("Esta pregunta es obligatoria.")).toBeVisible();
      await page.getByText("Opción A").click();
      const sobra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(sobra).toBeLessThanOrEqual(0);
      if (process.env.ALIX_CAPTURAS) await page.screenshot({ path: `${process.env.ALIX_CAPTURAS}/asistente-${viewport.width}.png`, fullPage: true });
      await page.getByRole("button", { name: "Continuar" }).click();

      await expect(page.getByRole("heading", { name: "Madurez" })).toBeVisible();
      await page.getByText("Bastante").click();
      await page.getByRole("button", { name: "Continuar" }).click();
      await expect(page.getByRole("heading", { name: "Ya casi terminamos" })).toBeVisible();
      expect(errores).toEqual([]);
    });
  });
}

test("recargar conserva la sección y las respuestas", async ({ page }) => {
  await simularApi(page);
  await page.goto("/diagnostico");
  await page.getByText("Opción B").click();
  await page.getByRole("button", { name: "Continuar" }).click();
  await expect(page.getByRole("heading", { name: "Madurez" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Madurez" })).toBeVisible();
  await page.getByRole("button", { name: "Volver" }).click();
  await expect(page.getByLabel("Opción B")).toBeChecked();
});

test("si cambia la versión de la encuesta, descarta lo guardado", async ({ page }) => {
  await simularApi(page);
  await page.goto("/diagnostico");
  await page.getByText("Opción B").click();
  await page.unroute("**/publico/encuesta");
  await simularApi(page, { ...ENCUESTA, version: 8 });
  await page.reload();
  await expect(page.getByRole("heading", { name: "Contexto" })).toBeVisible();
  await expect(page.getByLabel("Opción B")).not.toBeChecked();
});

test("no deja cookies y solo guarda respuestas de la encuesta", async ({ page, context }) => {
  await simularApi(page);
  await page.goto("/diagnostico");
  await page.getByText("Opción A").click();
  expect(await context.cookies()).toEqual([]);
  const guardado = await page.evaluate(() => JSON.parse(localStorage.getItem("alix-diagnostico-v3")!));
  expect(Object.keys(guardado).sort()).toEqual(["paso", "respuestas", "seccion", "version"]);
});

test("se puede responder solo con el teclado", async ({ page }) => {
  await simularApi(page);
  await page.goto("/diagnostico");
  await page.getByRole("button", { name: "Continuar" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Opción A")).toBeFocused();
  await page.keyboard.press("Space");
  await expect(page.getByLabel("Opción A")).toBeChecked();
});
