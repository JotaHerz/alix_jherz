// T15: orden de secciones, botón sin desplazamiento y marca (REQ-1.1 a 1.3).
import { expect, test } from "@playwright/test";

const PANTALLAS = [
  { width: 360, height: 640 },
  { width: 1366, height: 768 },
];
const ORDEN = ["propuesta", "recibe", "tiempo", "como-funciona", "metodo", "alix", "preguntas", "iniciar"];
const CAPTURAS = process.env.ALIX_CAPTURAS;

for (const viewport of PANTALLAS) {
  test.describe(`${viewport.width}×${viewport.height}`, () => {
    test.use({ viewport });

    test("el botón se ve sin desplazarse y lleva al diagnóstico", async ({ page }) => {
      await page.goto("/");
      const boton = page.locator('[data-seccion="propuesta"]').getByRole("link", { name: "Iniciar diagnóstico" });
      await expect(boton).toBeInViewport({ ratio: 1 });
      expect(await page.evaluate(() => window.scrollY)).toBe(0);
      await expect(boton).toHaveAttribute("href", "/diagnostico");
      if (CAPTURAS) {
        await page.screenshot({ path: `${CAPTURAS}/inicio-${viewport.width}.png` });
        await page.screenshot({ path: `${CAPTURAS}/completa-${viewport.width}.png`, fullPage: true });
      }
    });

    test("no hay desplazamiento horizontal", async ({ page }) => {
      await page.goto("/");
      const sobra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(sobra).toBeLessThanOrEqual(0);
    });
  });
}

test("las secciones van en el orden de REQ-1.1", async ({ page }) => {
  await page.goto("/");
  const secciones = await page.locator("[data-seccion]").evaluateAll((els) => els.map((e) => e.getAttribute("data-seccion")));
  expect(secciones).toEqual(ORDEN);
});

test("el método muestra las cinco letras con su fase de ALIX (D10)", async ({ page }) => {
  await page.goto("/");
  const filas = page.locator('[data-seccion="metodo"] li');
  await expect(filas).toHaveCount(5);
  await expect(filas.nth(0)).toContainText("Journey");
  await expect(filas.nth(0)).toContainText("Análisis del negocio");
  await expect(filas.nth(4)).toContainText("Zero to Value");
  await expect(filas.nth(4)).toContainText("Medición del valor");
});

test("las preguntas frecuentes responden qué hacen con los datos y lo enlazan", async ({ page }) => {
  await page.goto("/");
  const preguntas = page.locator('[data-seccion="preguntas"]');
  await expect(preguntas.getByText("¿Qué hacen con mis datos?")).toBeVisible();
  await expect(preguntas.getByRole("link", { name: "política de tratamiento de datos" })).toHaveAttribute("href", "/politica-datos");
});

for (const ruta of ["/", "/diagnostico", "/politica-datos", "/no-existe"]) {
  test(`${ruta} enlaza la política de datos`, async ({ page }) => {
    await page.goto(ruta);
    await expect(page.locator("footer").getByRole("link", { name: "Política de tratamiento de datos" })).toHaveAttribute("href", "/politica-datos");
  });
}

test("la página principal no carga JavaScript ni recursos de terceros", async ({ page }) => {
  const externos: string[] = [];
  const scripts: string[] = [];
  page.on("request", (r) => {
    if (!r.url().startsWith("http://localhost:4321")) externos.push(r.url());
    if (r.resourceType() === "script") scripts.push(r.url());
  });
  await page.goto("/", { waitUntil: "networkidle" });
  expect(externos).toEqual([]);
  expect(scripts).toEqual([]);
});

test("no hay errores en consola y todas las imágenes cargan", async ({ page }) => {
  const errores: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errores.push(m.text()); });
  page.on("pageerror", (e) => errores.push(e.message));
  await page.goto("/", { waitUntil: "networkidle" });
  const rotas = await page.locator("img").evaluateAll((imgs) => imgs.filter((i) => !(i as HTMLImageElement).complete || (i as HTMLImageElement).naturalWidth === 0).length);
  expect(rotas).toBe(0);
  expect(errores).toEqual([]);
});

test("conserva Open Graph, canónica y contacto de la landing actual", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute("href", "https://www.jherz.tech/");
  await expect(page.locator('meta[property="og:image"]')).toHaveAttribute("content", "https://www.jherz.tech/assets/og-jherz-tech.png");
  await expect(page.locator('meta[name="theme-color"]')).toHaveAttribute("content", "#02060d");
  await expect(page.locator('footer a[href="mailto:soluciones@jherz.tech"]')).toBeVisible();
  await expect(page.locator("footer")).toContainText("@Jherz.Tech");
  const og = await page.request.get("/assets/og-jherz-tech.png");
  expect(og.status()).toBe(200);
});

test("el cuestionario y la política provisional no se indexan", async ({ page }) => {
  for (const ruta of ["/diagnostico", "/politica-datos"]) {
    await page.goto(ruta);
    await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", "noindex");
  }
});
