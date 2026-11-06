import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

// T19: sin violaciones serias de accesibilidad (plan §13). Las moderadas y menores no bloquean, como dice el criterio.
export async function sinViolacionesSerias(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  const serias = violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
  expect(serias, `en ${page.url()}`).toEqual([]);
}
