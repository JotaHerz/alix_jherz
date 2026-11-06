import { expect, type Page, test } from "@playwright/test";
import { sinViolacionesSerias } from "../e2e/axe";

// T19: landing → cuestionario → registro → resultado → informe → agendar → derechos. API, cola y Postgres reales, con correo falso.
const API = "http://localhost:8010";
const TURNSTILE_FALSO = "window.turnstile={render:(c,o)=>{setTimeout(()=>o.callback('token-e2e'));return 'w'},reset(){},remove(){}}";

interface Correo { para: string; asunto: string; html: string; tipo: string; adjuntos: string[] }

async function correosDe(page: Page, para: string, tipo: string): Promise<Correo[]> {
  const todos: Correo[] = await (await page.request.get(`${API}/__correos`)).json();
  return todos.filter((c) => c.para === para && c.tipo === tipo);
}

async function esperarCorreo(page: Page, para: string, tipo: string): Promise<Correo> {
  await expect.poll(async () => (await correosDe(page, para, tipo)).length, { timeout: 15_000 }).toBeGreaterThan(0);
  return (await correosDe(page, para, tipo))[0];
}

function enlace(html: string, texto: string): string {
  const coincidencia = [...html.matchAll(/<a [^>]*href="([^"]+)"[^>]*>([^<]+)<\/a>/g)].find((m) => m[2].trim() === texto);
  if (!coincidencia) throw new Error(`El correo no trae el enlace "${texto}"`);
  return coincidencia[1].replaceAll("&amp;", "&");
}

// Responde lo que haya en pantalla, sin conocer las preguntas: salen del YAML real. Multiple es opcional, así que se elige solo la primera.
async function responderSeccion(page: Page) {
  const preguntas = page.locator("fieldset[data-pregunta]");
  await expect(preguntas.first()).toBeVisible();
  for (let i = 0; i < await preguntas.count(); i += 1) {
    const pregunta = preguntas.nth(i);
    const radios = pregunta.locator('input[type="radio"]');
    if (await radios.count()) await radios.nth(Math.min(2, (await radios.count()) - 1)).check();
    else await pregunta.locator('input[type="checkbox"]').first().check();
  }
}

for (const viewport of [{ width: 360, height: 640 }, { width: 1366, height: 768 }]) {
  test(`flujo completo en ${viewport.width}×${viewport.height}`, async ({ page }) => {
    const correo = `ana.${viewport.width}@empresa.co`;
    const errores: string[] = [];
    let secciones = 0;
    page.on("console", (m) => { if (m.type() === "error") errores.push(m.text()); });
    page.on("pageerror", (e) => errores.push(e.message));
    await page.setViewportSize(viewport);
    await page.route("**/turnstile/v0/api.js*", (r) => r.fulfill({ contentType: "text/javascript", body: TURNSTILE_FALSO }));

    // Landing y cuestionario, con las preguntas reales
    await page.goto("/");
    await page.getByRole("link", { name: "Iniciar diagnóstico" }).first().click();
    const registro = page.getByRole("heading", { name: "Ya casi terminamos" });
    await expect(page.locator("fieldset[data-pregunta]").first()).toBeVisible();
    await sinViolacionesSerias(page);
    while (!(await registro.isVisible())) {
      await responderSeccion(page);
      await page.getByRole("button", { name: "Continuar" }).click();
      secciones += 1;
      expect(secciones, "demasiadas secciones: algo no avanza").toBeLessThan(15);
      await expect(registro.or(page.locator("fieldset[data-pregunta]").first())).toBeVisible();
    }
    expect(secciones).toBeGreaterThan(1);

    // Registro: la autorización llega de la API real y no viene marcada
    const casillas = page.locator('.autorizacion input[type="checkbox"]');
    await expect(casillas).toHaveCount(2);
    await expect(casillas.nth(0)).not.toBeChecked();
    await expect(casillas.nth(1)).not.toBeChecked();
    await page.getByLabel("Nombre", { exact: true }).fill("Ana Ruiz");
    await page.getByLabel("Correo", { exact: true }).fill(correo);
    await page.getByLabel("Organización", { exact: true }).fill("Empresa SAS");
    await page.getByLabel("Cargo", { exact: true }).fill("Gerente");
    await page.getByLabel("Ciudad", { exact: true }).fill("Bogotá");
    await casillas.nth(0).check();
    await sinViolacionesSerias(page);
    await page.getByRole("button", { name: "Ver mi resultado" }).dblclick();

    // Resultado calculado por el servidor
    await expect(page.getByRole("heading", { name: "Su resultado" })).toBeFocused();
    await expect(page.locator("[data-eje]")).toHaveCount(8);
    await sinViolacionesSerias(page);
    const guardado = await page.evaluate(() => JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }));
    expect(guardado).not.toContain(correo);
    expect(await page.context().cookies()).toEqual([]);

    // Informe en la cola real: un solo correo pese al doble clic, con PDF, botones y canal de derechos
    const informe = await esperarCorreo(page, correo, "enviar_informe");
    expect(await correosDe(page, correo, "enviar_informe")).toHaveLength(1);
    expect(informe.adjuntos).toHaveLength(1);
    expect(informe.html).toContain("/derechos");

    // Al administrador solo le llega lo de REQ-7.2
    const avisos: Correo[] = (await (await page.request.get(`${API}/__correos`)).json()).filter((c: Correo) => c.tipo === "notificar_admin");
    expect(avisos.length).toBeGreaterThan(0);
    expect(avisos.some((a) => a.html.includes(correo))).toBe(false);

    // Agendar: abrir el enlace no cambia nada; el botón confirma y lleva a Cal.com
    await page.goto(enlace(informe.html, "Agendar"));
    await expect(page.getByRole("button", { name: "Confirmar y agendar" })).toBeVisible();
    await sinViolacionesSerias(page);
    // En el arnés, la "agenda" es una página local: así el navegador sigue la redirección de verdad.
    await page.getByRole("button", { name: "Confirmar y agendar" }).click();
    await page.waitForURL("**/politica-datos*");
    expect(new URL(page.url()).searchParams.get("metadata[diagnostico_id]")).toMatch(/^[0-9a-f-]{36}$/);
    expect(decodeURIComponent(page.url())).not.toMatch(/Ana|empresa\.co/); // el historial del navegador no guarda datos personales

    // Derechos: formulario → correo con enlace → confirmar → aviso al administrador sin copiar datos
    await page.goto("/derechos");
    await page.getByLabel("Correo").fill(correo);
    await page.getByLabel("Eliminar mis datos").check();
    await page.getByRole("button", { name: "Enviar la solicitud" }).click();
    await expect(page.getByRole("status")).toContainText("le enviamos un enlace");
    const confirmar = await esperarCorreo(page, correo, "confirmar_derechos");
    await page.goto(enlace(confirmar.html, "Confirmar la solicitud"));
    await page.getByRole("button", { name: "Confirmar la solicitud" }).click();
    await expect(page.getByRole("heading", { name: "Solicitud confirmada" })).toBeVisible();
    await sinViolacionesSerias(page);
    await expect.poll(async () => {
      const todos: Correo[] = await (await page.request.get(`${API}/__correos`)).json();
      return todos.filter((c) => c.tipo === "notificar_derechos").length;
    }, { timeout: 15_000 }).toBeGreaterThan(0);

    expect(errores).toEqual([]);
  });
}
