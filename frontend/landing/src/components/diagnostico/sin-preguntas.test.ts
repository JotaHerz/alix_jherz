// @vitest-environment node
// REQ-2.8: ningún texto ni id de la encuesta real puede estar escrito en el código del frontend.
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";

const RAIZ = resolve(__dirname, "../../..");
const YAML = readFileSync(resolve(RAIZ, "../../encuesta/madurez_digital.yaml"), "utf-8");

function archivos(directorio: string): string[] {
  return readdirSync(directorio, { withFileTypes: true }).flatMap((e) => {
    const ruta = join(directorio, e.name);
    if (e.isDirectory()) return archivos(ruta);
    return /\.(astro|tsx?|css)$/.test(e.name) && !e.name.includes(".test.") ? [ruta] : [];
  });
}

// Las preguntas vienen en dos formatos: en varias líneas o en una, {id: x, tipo: y, texto: "..."}.
const textos = [...YAML.matchAll(/\btexto:\s*"?([^"\n}]+?)"?\s*[}\n]/g)].map((m) => m[1]);
const ids = [...YAML.matchAll(/\bid:\s*(\w+)[,\s]+tipo:/g)].map((m) => m[1]);

describe("sin preguntas en el frontend", () => {
  it("el YAML se leyó de verdad: las 24 preguntas", () => {
    expect(textos).toHaveLength(24);
    expect(ids).toHaveLength(24);
    expect(ids).toContain("ctx_sector");
    expect(ids).toContain("est_1");
  });

  it.each(archivos(resolve(RAIZ, "src")))("%s no contiene textos ni ids de la encuesta", (ruta) => {
    const contenido = readFileSync(ruta, "utf-8");
    expect(textos.filter((t) => contenido.includes(t))).toEqual([]);
    expect(ids.filter((id) => new RegExp(`\\b${id}\\b`).test(contenido))).toEqual([]);
  });
});
