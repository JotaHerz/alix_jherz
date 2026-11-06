// T16: el asistente en un navegador real, con la API simulada. El flujo contra la API real se comprueba aparte.
import { expect, type Page, test } from "@playwright/test";
import { sinViolacionesSerias } from "./axe";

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
const AUTORIZACION = {
  version: "1.0",
  politica_url: "/politica-datos",
  finalidades: [
    { id: "informe", obligatoria: true, texto: "Autorizo la finalidad uno." },
    { id: "contenido", obligatoria: false, texto: "Autorizo la finalidad dos." },
  ],
};
const TURNSTILE_FALSO = "window.turnstile={render:(c,o)=>{setTimeout(()=>o.callback('token-e2e'));return 'w'},reset(){},remove(){}}";
const RESULTADO = {
  diagnostico_id: "11111111-1111-1111-1111-111111111111",
  indice: 42,
  nivel: 2,
  nombre_nivel: "Emergente",
  dimensiones: Array.from({ length: 8 }, (_, i) => ({ dimension: `d${i}`, nombre: `Dimensión ${i + 1}`, puntaje: 1 + i * 0.5, nivel: 1 })),
  bloqueantes: [{ nombre: "Procesos", nivel: "critica" }],
  mensaje_bloqueantes: null,
  url_agenda: "https://cal.com/jherz/devolucion",
};

async function simularApi(page: Page, encuesta: object = ENCUESTA) {
  await page.route("**/publico/encuesta", (r) => r.fulfill({ status: 200, json: encuesta, headers: CORS }));
  await page.route("**/publico/eventos", (r) => r.fulfill({ status: 204, headers: CORS }));
  await page.route("**/publico/autorizacion", (r) => r.fulfill({ status: 200, json: AUTORIZACION, headers: CORS }));
  await page.route("**/turnstile/v0/api.js*", (r) => r.fulfill({ contentType: "text/javascript", body: TURNSTILE_FALSO }));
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

async function llegarAlRegistro(page: Page) {
  await simularApi(page);
  await page.goto("/diagnostico");
  await page.getByText("Opción A").click();
  await page.getByRole("button", { name: "Continuar" }).click();
  await page.getByText("Bastante").click();
  await page.getByRole("button", { name: "Continuar" }).click();
  await expect(page.getByRole("heading", { name: "Ya casi terminamos" })).toBeVisible();
}

async function llenarRegistro(page: Page) {
  await page.getByLabel("Nombre").fill("Ana Ruiz");
  await page.getByLabel("Correo").fill("ana@empresa.co");
  await page.getByLabel("Organización").fill("Empresa SAS");
  await page.getByLabel("Cargo").fill("Gerente");
  await page.getByLabel("Ciudad").fill("Bogotá");
  await page.getByLabel("Autorizo la finalidad uno.").check();
}

for (const viewport of [{ width: 360, height: 640 }, { width: 1366, height: 768 }]) {
  test(`registro y resultado en ${viewport.width}×${viewport.height}: un solo envío y nada guardado`, async ({ page }) => {
    await page.setViewportSize(viewport);
    let envios = 0;
    await page.route("**/publico/diagnosticos", async (r) => {
      envios += 1;
      await new Promise((f) => setTimeout(f, 200));
      await r.fulfill({ status: 201, json: RESULTADO, headers: { ...CORS, "access-control-allow-headers": "*" } });
    });
    await llegarAlRegistro(page);
    await expect(page.getByLabel("Autorizo la finalidad uno.")).not.toBeChecked();
    await expect(page.getByLabel("Autorizo la finalidad dos.")).not.toBeChecked();
    await llenarRegistro(page);
    await sinViolacionesSerias(page);
    if (process.env.ALIX_CAPTURAS) await page.screenshot({ path: `${process.env.ALIX_CAPTURAS}/registro-${viewport.width}.png`, fullPage: true });
    await page.getByRole("button", { name: "Ver mi resultado" }).dblclick();

    await expect(page.getByRole("heading", { name: "Su resultado" })).toBeFocused();
    expect(envios).toBe(1);
    await expect(page.locator("[data-eje]")).toHaveCount(8);
    await expect(page.getByRole("link", { name: "Agendar sesión de devolución" })).toBeVisible();
    await sinViolacionesSerias(page);
    const sobra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(sobra).toBeLessThanOrEqual(0);
    if (process.env.ALIX_CAPTURAS) await page.screenshot({ path: `${process.env.ALIX_CAPTURAS}/resultado-${viewport.width}.png`, fullPage: true });

    const guardado = await page.evaluate(() => JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }));
    expect(guardado).not.toContain("ana@empresa.co");
    expect(await page.evaluate(() => localStorage.getItem("alix-diagnostico-v3"))).toBeNull();
  });
}

test("el correo inválido se señala junto al campo y no envía", async ({ page }) => {
  let envios = 0;
  await page.route("**/publico/diagnosticos", (r) => { envios += 1; return r.abort(); });
  await llegarAlRegistro(page);
  await llenarRegistro(page);
  await page.getByLabel("Correo").fill("no-es-correo");
  await page.getByRole("button", { name: "Ver mi resultado" }).click();
  await expect(page.locator("#error-correo")).toHaveText("Escriba un correo válido.");
  await expect(page.getByLabel("Correo")).toBeFocused();
  expect(envios).toBe(0);
});

test("Turnstile solo se pide al llegar al registro", async ({ page }) => {
  const pedidos: string[] = [];
  page.on("request", (r) => { if (r.url().includes("turnstile")) pedidos.push(r.url()); });
  await simularApi(page);
  await page.goto("/diagnostico");
  await page.getByText("Opción A").click();
  await page.getByRole("button", { name: "Continuar" }).click();
  await page.getByText("Bastante").click();
  expect(pedidos).toEqual([]);
  await page.getByRole("button", { name: "Continuar" }).click();
  await expect(page.getByLabel("Nombre")).toBeVisible();
  await expect.poll(() => pedidos.length).toBe(1);
});
