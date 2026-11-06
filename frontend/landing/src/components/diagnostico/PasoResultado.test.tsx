import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PasoResultado } from "./PasoResultado";
import type { Resultado } from "./registro";

const DIMENSIONES = Array.from({ length: 8 }, (_, i) => ({ dimension: `d${i}`, nombre: `Dimensión ${i + 1}`, puntaje: 1 + i * 0.5, nivel: 1 }));
const BASE: Resultado = {
  diagnostico_id: "d-1",
  indice: 42,
  nivel: 2,
  nombre_nivel: "Emergente",
  dimensiones: DIMENSIONES,
  bloqueantes: [{ nombre: "Procesos", nivel: "critica" }, { nombre: "Datos", nivel: "alta" }, { nombre: "Cultura", nivel: "media" }],
  mensaje_bloqueantes: null,
  url_agenda: "https://cal.com/jherz/devolucion",
};
const DATOS = { nombre: "Ana Ruiz", correo: "ana@empresa.co", organizacion: "E", cargo: "G", ciudad: "B", telefono: "" };

let baliza: ReturnType<typeof vi.fn>;

function montar(resultado: Partial<Resultado> = {}) {
  return render(<PasoResultado api="https://api" resultado={{ ...BASE, ...resultado }} datos={DATOS} />);
}

beforeEach(() => {
  baliza = vi.fn(() => true);
  Object.defineProperty(navigator, "sendBeacon", { value: baliza, configurable: true });
});
afterEach(cleanup);

describe("resumen", () => {
  it("muestra índice, nivel y el aviso del informe", () => {
    montar();
    expect(screen.getByText("42")).toBeTruthy();
    expect(screen.getByText("Nivel 2: Emergente")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("ana@empresa.co");
  });
});

describe("radar", () => {
  it("tiene un eje por dimensión: 8 ejes", () => {
    const { container } = montar();
    expect(container.querySelectorAll("[data-eje]")).toHaveLength(8);
    expect(container.querySelector('[data-serie="puntajes"]')!.getAttribute("points")!.trim().split(" ")).toHaveLength(8);
  });

  it("un puntaje mayor queda más lejos del centro", () => {
    const { container } = montar();
    const puntos = container.querySelector('[data-serie="puntajes"]')!.getAttribute("points")!.split(" ").map((p) => p.split(",").map(Number));
    const distancia = ([x, y]: number[]) => Math.hypot(x - 160, y - 160);
    expect(distancia(puntos[0])).toBeCloseTo(25, 0);    // puntaje 1 de 5
    expect(distancia(puntos[7])).toBeGreaterThan(distancia(puntos[0]));
  });

  it("se describe para un lector de pantalla y lista los puntajes", () => {
    montar();
    expect(screen.getByRole("img").getAttribute("aria-label")).toContain("Dimensión 1: 1");
    expect(screen.getByText("Dimensión 8")).toBeTruthy();
  });
});

describe("bloqueantes", () => {
  it("muestra hasta 3, solo con nombre y nivel", () => {
    montar();
    expect(screen.getByText("Procesos").parentElement!.textContent).toContain("Crítico");
    expect(screen.getAllByRole("listitem").filter((li) => li.closest(".bloqueantes"))).toHaveLength(3);
  });

  it("sin bloqueantes muestra el mensaje de la API", () => {
    montar({ bloqueantes: [], mensaje_bloqueantes: "sin bloqueantes significativos" });
    expect(screen.getByText("sin bloqueantes significativos")).toBeTruthy();
  });
});

describe("agenda", () => {
  it("el botón asocia el diagnóstico sin datos personales en la URL y abre aparte", () => {
    montar();
    const enlace = screen.getByRole("link", { name: "Agendar sesión de devolución" });
    const href = enlace.getAttribute("href")!;
    const url = new URL(href);
    expect([...url.searchParams.keys()]).toEqual(["metadata[diagnostico_id]"]);
    expect(url.searchParams.get("metadata[diagnostico_id]")).toBe("d-1");
    expect(decodeURIComponent(href)).not.toMatch(/Ana|empresa\.co/);
    expect(enlace.getAttribute("target")).toBe("_blank");
    expect(enlace.getAttribute("rel")).toContain("noreferrer");
  });

  it("el botón no llama a la API de agendar: no verifica el correo (REQ-6.1)", async () => {
    vi.stubGlobal("fetch", vi.fn());
    montar();
    const u = userEvent.setup();
    const enlace = screen.getByRole("link", { name: "Agendar sesión de devolución" });
    enlace.addEventListener("click", (e) => e.preventDefault());
    await u.click(enlace);
    expect(fetch).not.toHaveBeenCalled();
    const cuerpo = JSON.parse(await (baliza.mock.calls[0][1] as Blob).text());
    expect(cuerpo.tipo).toBe("clic_agendar");
    expect(JSON.stringify(cuerpo)).not.toContain("ana@empresa.co");
    vi.unstubAllGlobals();
  });

  it("sin URL de agenda ofrece escribir, sin un botón roto", () => {
    montar({ url_agenda: null });
    expect(screen.queryByRole("link", { name: "Agendar sesión de devolución" })).toBeNull();
    expect(screen.getByRole("link", { name: "soluciones@jherz.tech" })).toBeTruthy();
  });
});
