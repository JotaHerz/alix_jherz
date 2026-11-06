import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Asistente } from "./Asistente";
import { ENCUESTA } from "./fixtures";
import { CLAVE } from "./persistencia";

const API = "https://api.prueba";
const AUTORIZACION = { version: "1", politica_url: "/politica-datos", finalidades: [{ id: "informe", obligatoria: true, texto: "Autorizo." }] };
let baliza: ReturnType<typeof vi.fn>;

function encuestaResponde(respuestas: Array<Response | Error> = []): ReturnType<typeof vi.fn> {
  const simulado = vi.fn(async (url: string) => {
    const siguiente = respuestas.shift();
    if (siguiente instanceof Error) throw siguiente;
    return siguiente ?? new Response(JSON.stringify(url.endsWith("/publico/autorizacion") ? AUTORIZACION : ENCUESTA), { status: 200 });
  });
  vi.stubGlobal("fetch", simulado);
  return simulado;
}

async function eventos(): Promise<Array<Record<string, string>>> {
  const blobs = baliza.mock.calls.map((c) => c[1] as Blob);
  return Promise.all(blobs.map(async (b) => JSON.parse(await b.text())));
}

async function montar() {
  render(<Asistente api={API} />);
  await screen.findByRole("heading", { level: 1 });
  return userEvent.setup();
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  window.scrollTo = vi.fn() as typeof window.scrollTo; // jsdom no lo implementa
  baliza = vi.fn(() => true);
  Object.defineProperty(navigator, "sendBeacon", { value: baliza, configurable: true });
  encuestaResponde();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("el formulario sale de la API", () => {
  it("pide la encuesta a la URL configurada y muestra lo que llega", async () => {
    await montar();
    expect(fetch).toHaveBeenCalledWith(`${API}/publico/encuesta`);
    expect(screen.getByRole("heading", { name: "Contexto" })).toBeTruthy();
    expect(screen.getByText("¿Pregunta uno?")).toBeTruthy();
    expect(screen.getByLabelText("Opción A")).toBeTruthy();
  });

  it("la escala usa las etiquetas de la encuesta y guarda el número", async () => {
    const u = await montar();
    await u.click(screen.getByLabelText("Opción A"));
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    await u.click(await screen.findByLabelText("Bastante"));
    expect(JSON.parse(localStorage.getItem(CLAVE)!).respuestas.dos).toBe(4);
  });

  it("si la carga falla, permite reintentar", async () => {
    encuestaResponde([new Error("sin red")]);
    render(<Asistente api={API} />);
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("heading", { name: "Contexto" })).toBeTruthy();
  });

  it("un error del servidor también se muestra", async () => {
    encuestaResponde([new Response("", { status: 500 })]);
    render(<Asistente api={API} />);
    expect(await screen.findByText("No pudimos cargar el cuestionario")).toBeTruthy();
  });
});

describe("avance y obligatorias", () => {
  it("no avanza sin responder y lo indica junto a la pregunta, con el foco en ella", async () => {
    const u = await montar();
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    const alerta = screen.getByRole("alert");
    expect(alerta.textContent).toContain("obligatoria");
    expect(alerta.closest("fieldset")?.getAttribute("data-pregunta")).toBe("uno");
    expect(screen.getByRole("heading", { name: "Contexto" })).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByLabelText("Opción A"));
  });

  it("responder quita el aviso", async () => {
    const u = await montar();
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    await u.click(screen.getByLabelText("Opción B"));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("la múltiple sin selección deja avanzar", async () => {
    const u = await montar();
    await u.click(screen.getByLabelText("Opción A"));
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    expect(await screen.findByRole("heading", { name: "Madurez" })).toBeTruthy();
  });

  it("la múltiple marca opcional y bloquea lo que pase del tope", async () => {
    const u = await montar();
    expect(screen.getByText("(opcional)")).toBeTruthy();
    await u.click(screen.getByLabelText("Equis"));
    await u.click(screen.getByLabelText("Ye"));
    expect((screen.getByLabelText("Zeta") as HTMLInputElement).disabled).toBe(true);
    await u.click(screen.getByLabelText("Ye"));
    expect((screen.getByLabelText("Zeta") as HTMLInputElement).disabled).toBe(false);
  });

  it("muestra el progreso", async () => {
    const u = await montar();
    expect(screen.getByText(/Sección 1 de 3/)).toBeTruthy();
    await u.click(screen.getByLabelText("Opción A"));
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    expect(await screen.findByText(/Sección 2 de 3 · 33 %/)).toBeTruthy();
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("33");
  });

  it("al cambiar de sección el foco va al título", async () => {
    const u = await montar();
    await u.click(screen.getByLabelText("Opción A"));
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    const titulo = await screen.findByRole("heading", { name: "Madurez" });
    await waitFor(() => expect(document.activeElement).toBe(titulo));
  });

  it("todas las respuestas llevan al paso de registro", async () => {
    const u = await montar();
    await u.click(screen.getByLabelText("Opción A"));
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    await u.click(await screen.findByLabelText("Algo"));
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    await screen.findByRole("heading", { name: "Cierre" });
    await u.click(screen.getByLabelText("Mucho"));
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    expect(await screen.findByRole("heading", { name: "Ya casi terminamos" })).toBeTruthy();
  });
});

describe("volver", () => {
  it("la primera sección no ofrece volver", async () => {
    await montar();
    expect(screen.queryByRole("button", { name: "Volver" })).toBeNull();
  });

  it("vuelve con la respuesta marcada", async () => {
    const u = await montar();
    await u.click(screen.getByLabelText("Opción B"));
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    await u.click(await screen.findByRole("button", { name: "Volver" }));
    expect((await screen.findByLabelText<HTMLInputElement>("Opción B")).checked).toBe(true);
  });
});

describe("recarga", () => {
  it("una nueva carga retoma sección y respuestas", async () => {
    const u = await montar();
    await u.click(screen.getByLabelText("Opción B"));
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    await screen.findByRole("heading", { name: "Madurez" });
    cleanup();
    await montar();
    expect(screen.getByRole("heading", { name: "Madurez" })).toBeTruthy();
    const u2 = userEvent.setup();
    await u2.click(screen.getByRole("button", { name: "Volver" }));
    expect((await screen.findByLabelText<HTMLInputElement>("Opción B")).checked).toBe(true);
  });

  it("con otra versión de la encuesta empieza de cero", async () => {
    localStorage.setItem(CLAVE, JSON.stringify({ version: ENCUESTA.version - 1, seccion: 2, respuestas: { uno: "a" } }));
    await montar();
    expect(screen.getByRole("heading", { name: "Contexto" })).toBeTruthy();
    expect((screen.getByLabelText("Opción A") as HTMLInputElement).checked).toBe(false);
  });
});

describe("eventos", () => {
  it("abrir la página solo cuenta como visita", async () => {
    await montar();
    expect((await eventos()).map((e) => e.tipo)).toEqual(["visita"]);
  });

  it("la primera respuesta cuenta como inicio una sola vez", async () => {
    const u = await montar();
    await u.click(screen.getByLabelText("Opción A"));
    await u.click(screen.getByLabelText("Opción B"));
    expect((await eventos()).map((e) => e.tipo)).toEqual(["visita", "inicio"]);
  });

  it("se envían como texto plano y sin datos ajenos", async () => {
    await montar();
    const [url, blob] = baliza.mock.calls[0] as [string, Blob];
    expect(url).toBe(`${API}/publico/eventos`);
    expect(blob.type).toBe("text/plain");
    expect(Object.keys(JSON.parse(await blob.text())).sort()).toEqual(["sesion", "tipo"]);
  });

  it("al irse tras empezar cuenta el abandono de la sección a la vista", async () => {
    const u = await montar();
    await u.click(screen.getByLabelText("Opción A"));
    window.dispatchEvent(new Event("pagehide"));
    expect((await eventos()).at(-1)).toMatchObject({ tipo: "abandono_seccion", seccion: "Contexto" });
  });

  it("irse sin haber empezado no es abandono", async () => {
    await montar();
    window.dispatchEvent(new Event("pagehide"));
    expect((await eventos()).map((e) => e.tipo)).toEqual(["visita"]);
  });

  it("la sesión es la misma en toda la pestaña y es aleatoria", async () => {
    const u = await montar();
    await u.click(screen.getByLabelText("Opción A"));
    const [a, b] = await eventos();
    expect(a.sesion).toBe(b.sesion);
    expect(a.sesion).toMatch(/^[0-9a-f-]{36}$/);
    expect(document.cookie).toBe("");
  });

  it("si la baliza falla, el cuestionario sigue", async () => {
    baliza.mockImplementation(() => {
      throw new Error("bloqueada");
    });
    await montar();
    expect(screen.getByRole("heading", { name: "Contexto" })).toBeTruthy();
  });
});

describe("al registrarse", () => {
  it("muestra el resultado, borra lo guardado y deja de contar abandonos", async () => {
    const resultado = { diagnostico_id: "d", indice: 42, nivel: 2, nombre_nivel: "Emergente", dimensiones: [], bloqueantes: [], mensaje_bloqueantes: "sin bloqueantes significativos", url_agenda: null };
    vi.stubGlobal("fetch", vi.fn(async (url: string, opciones?: RequestInit) => {
      if (opciones?.method === "POST") return new Response(JSON.stringify(resultado), { status: 201 });
      return new Response(JSON.stringify(url.endsWith("/publico/autorizacion") ? AUTORIZACION : ENCUESTA), { status: 200 });
    }));
    window.turnstile = { render: (_c: HTMLElement, o: { callback: (t: string) => void }) => { o.callback("tok"); return "w"; }, reset() {}, remove() {} } as never;
    render(<Asistente api={API} sitioTurnstile="sitio" />);
    await screen.findByRole("heading", { level: 1 });
    const u = userEvent.setup();
    await u.click(screen.getByLabelText("Opción A"));
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    await u.click(await screen.findByLabelText("Algo"));
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    await screen.findByRole("heading", { name: "Cierre" });
    await u.click(screen.getByLabelText("Mucho"));
    await u.click(screen.getByRole("button", { name: "Continuar" }));
    await u.type(await screen.findByLabelText("Nombre"), "Ana");
    await u.type(screen.getByLabelText("Correo"), "ana@empresa.co");
    await u.type(screen.getByLabelText("Organización"), "E");
    await u.type(screen.getByLabelText("Cargo"), "G");
    await u.type(screen.getByLabelText("Ciudad"), "B");
    await u.click(screen.getByLabelText("Autorizo."));
    await u.click(screen.getByRole("button", { name: "Ver mi resultado" }));

    const titulo = await screen.findByRole("heading", { name: "Su resultado" });
    await waitFor(() => expect(document.activeElement).toBe(titulo));
    expect(localStorage.getItem(CLAVE)).toBeNull();
    const antes = baliza.mock.calls.length;
    window.dispatchEvent(new Event("pagehide"));
    expect(baliza.mock.calls.length).toBe(antes);
    delete window.turnstile;
  });
});
