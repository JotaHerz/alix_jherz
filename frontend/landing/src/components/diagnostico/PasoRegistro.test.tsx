import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, type Mock, vi } from "vitest";
import { PasoRegistro } from "./PasoRegistro";
import { CLAVE_ENVIO } from "./persistencia";

const AUTORIZACION = {
  version: "1.0",
  politica_url: "/politica-datos",
  finalidades: [
    { id: "informe", obligatoria: true, texto: "Texto servido finalidad uno." },
    { id: "contenido", obligatoria: false, texto: "Texto servido finalidad dos." },
  ],
};
const RESULTADO = { diagnostico_id: "d", indice: 50, nivel: 3, nombre_nivel: "Definido", dimensiones: [], bloqueantes: [], mensaje_bloqueantes: "x", url_agenda: null };

let respuestasPost: Array<Response | Promise<Response>>;
let cuerposPost: Array<{ cuerpo: Record<string, any>; clave: string }>;
let turnstile: { render: ReturnType<typeof vi.fn>; reset: ReturnType<typeof vi.fn>; remove: ReturnType<typeof vi.fn> };
let onResultado: Mock<() => void>;

function json(status: number, cuerpo: unknown) {
  return new Response(JSON.stringify(cuerpo), { status });
}

function emitirToken(token = "tok-1") {
  const opciones = turnstile.render.mock.calls[0][1];
  act(() => opciones.callback(token));
}

async function montar(sitio = "sitio") {
  onResultado = vi.fn<() => void>();
  render(<PasoRegistro api="https://api" sitioTurnstile={sitio} respuestas={{ uno: "a" }} onVolver={() => {}} onResultado={onResultado} />);
  await screen.findByLabelText(/Texto servido finalidad uno/);
  if (sitio) await waitFor(() => expect(turnstile.render).toHaveBeenCalled()); // el widget se monta en una microtarea
  return userEvent.setup();
}

async function llenar(u: ReturnType<typeof userEvent.setup>) {
  await u.type(screen.getByLabelText("Nombre"), "Ana Ruiz");
  await u.type(screen.getByLabelText("Correo"), "ana@empresa.co");
  await u.type(screen.getByLabelText("Organización"), "Empresa");
  await u.type(screen.getByLabelText("Cargo"), "Gerente");
  await u.type(screen.getByLabelText("Ciudad"), "Bogotá");
  await u.click(screen.getByLabelText(/Texto servido finalidad uno/));
}

const enviar = (u: ReturnType<typeof userEvent.setup>) => u.click(screen.getByRole("button", { name: "Ver mi resultado" }));

beforeEach(() => {
  localStorage.clear();
  respuestasPost = [];
  cuerposPost = [];
  turnstile = { render: vi.fn(() => "w1"), reset: vi.fn(), remove: vi.fn() };
  window.turnstile = turnstile as never;
  vi.stubGlobal("fetch", vi.fn(async (url: string, opciones?: RequestInit) => {
    if (url.endsWith("/publico/autorizacion")) return json(200, AUTORIZACION);
    cuerposPost.push({ cuerpo: JSON.parse(opciones!.body as string), clave: (opciones!.headers as Record<string, string>)["Idempotency-Key"] });
    return respuestasPost.shift() ?? json(201, RESULTADO);
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  delete window.turnstile;
});

describe("autorizaciones", () => {
  it("son dos casillas separadas, sin premarcar, con el texto de la API", async () => {
    await montar();
    const uno = screen.getByLabelText(/Texto servido finalidad uno/) as HTMLInputElement;
    const dos = screen.getByLabelText(/Texto servido finalidad dos/) as HTMLInputElement;
    expect(uno).not.toBe(dos);
    expect(uno.checked).toBe(false);
    expect(dos.checked).toBe(false);
  });

  it("enlaza la política que indica la API", async () => {
    await montar();
    expect(screen.getByRole("link", { name: "política de tratamiento de datos" }).getAttribute("href")).toBe("/politica-datos");
  });

  it("sin autorización no envía y explica por qué", async () => {
    const u = await montar();
    emitirToken();
    await u.type(screen.getByLabelText("Nombre"), "Ana");
    await enviar(u);
    expect(screen.getByText("Necesitamos su autorización para enviarle el informe.")).toBeTruthy();
    expect(cuerposPost).toEqual([]);
  });

  it("la finalidad 2 es opcional y se envía lo que eligió", async () => {
    const u = await montar();
    emitirToken();
    await llenar(u);
    await enviar(u);
    await waitFor(() => expect(cuerposPost).toHaveLength(1));
    expect(cuerposPost[0].cuerpo.consentimiento).toEqual({ acepta_informe_contacto: true, acepta_contenido: false, version_autorizacion: "1.0" });
  });

  it("si falla la carga, permite reintentar", async () => {
    vi.mocked(fetch).mockImplementationOnce(async () => { throw new Error("sin red"); });
    onResultado = vi.fn<() => void>();
    render(<PasoRegistro api="https://api" sitioTurnstile="sitio" respuestas={{}} onVolver={() => {}} onResultado={onResultado} />);
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Reintentar" }));
    expect(await screen.findByLabelText(/Texto servido finalidad uno/)).toBeTruthy();
  });
});

describe("errores de campos", () => {
  it("el correo inválido se señala junto al campo, con el foco en él", async () => {
    const u = await montar();
    emitirToken();
    await llenar(u);
    const correo = screen.getByLabelText("Correo");
    await u.clear(correo);
    await u.type(correo, "no-es-correo");
    await enviar(u);
    const error = screen.getByText("Escriba un correo válido.");
    expect(correo.getAttribute("aria-describedby")).toBe(error.id);
    expect(correo.getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(correo);
    expect(cuerposPost).toEqual([]);
  });

  it("corregir el campo quita su error", async () => {
    const u = await montar();
    await enviar(u);
    await u.type(screen.getByLabelText("Nombre"), "A");
    expect(screen.getByLabelText("Nombre").getAttribute("aria-invalid")).toBeNull();
  });

  it("el error del servidor también queda junto al campo", async () => {
    respuestasPost.push(json(422, { detail: { errores: [{ campo: "registro.correo", mensaje: "Del servidor." }] } }));
    const u = await montar();
    emitirToken();
    await llenar(u);
    await enviar(u);
    expect((await screen.findByText("Del servidor.")).id).toBe("error-correo");
  });
});

describe("doble clic", () => {
  it("dos clics rápidos hacen un solo envío", async () => {
    let soltar: (r: Response) => void = () => {};
    respuestasPost.push(new Promise((r) => { soltar = r; }));
    const u = await montar();
    emitirToken();
    await llenar(u);
    const boton = screen.getByRole("button", { name: "Ver mi resultado" });
    await u.dblClick(boton);
    await waitFor(() => expect(cuerposPost).toHaveLength(1));
    expect((screen.getByRole("button", { name: "Enviando…" }) as HTMLButtonElement).disabled).toBe(true);
    soltar(json(201, RESULTADO));
    await waitFor(() => expect(onResultado).toHaveBeenCalledTimes(1));
    expect(cuerposPost).toHaveLength(1);
  });

  it("un reintento tras un fallo usa la misma clave", async () => {
    respuestasPost.push(json(503, { detail: { errores: [{ campo: null, mensaje: "No disponible." }] } }));
    const u = await montar();
    emitirToken();
    await llenar(u);
    await enviar(u);
    await screen.findByText("No disponible.");
    emitirToken("tok-2");
    await enviar(u);
    await waitFor(() => expect(cuerposPost).toHaveLength(2));
    expect(cuerposPost[0].clave).toBe(cuerposPost[1].clave);
    expect(cuerposPost[1].cuerpo.turnstile_token).toBe("tok-2");
  });

  it("si el servidor dice que la clave se usó con otros datos, el siguiente intento usa otra", async () => {
    respuestasPost.push(json(422, { detail: { errores: [{ campo: "Idempotency-Key", mensaje: "Usada." }] } }));
    const u = await montar();
    emitirToken();
    await llenar(u);
    await enviar(u);
    await waitFor(() => expect(turnstile.reset).toHaveBeenCalled());
    emitirToken("tok-2");
    await enviar(u);
    await waitFor(() => expect(cuerposPost).toHaveLength(2));
    expect(cuerposPost[0].clave).not.toBe(cuerposPost[1].clave);
  });
});

describe("verificación anti-bot", () => {
  it("se carga con la clave de sitio, invisible salvo que haga falta", async () => {
    await montar("mi-sitio");
    await waitFor(() => expect(turnstile.render).toHaveBeenCalled());
    expect(turnstile.render.mock.calls[0][1]).toMatchObject({ sitekey: "mi-sitio", appearance: "interaction-only" });
  });

  it("sin token aún, avisa y no envía", async () => {
    const u = await montar();
    await llenar(u);
    await enviar(u);
    expect(screen.getByText(/terminando una verificación/)).toBeTruthy();
    expect(cuerposPost).toEqual([]);
  });

  it("sin clave de sitio lo dice y no envía", async () => {
    const u = await montar("");
    await llenar(u);
    await enviar(u);
    expect(screen.getByText(/No pudimos cargar la verificación/)).toBeTruthy();
    expect(cuerposPost).toEqual([]);
  });

  it("tras un rechazo reinicia el widget: el token es de un solo uso", async () => {
    respuestasPost.push(json(422, { detail: { errores: [{ campo: "turnstile_token", mensaje: "No pudimos confirmar." }] } }));
    const u = await montar();
    emitirToken();
    await llenar(u);
    await enviar(u);
    await screen.findByText("No pudimos confirmar.");
    expect(turnstile.reset).toHaveBeenCalledWith("w1");
    await enviar(u);
    expect(screen.getByText(/terminando una verificación/)).toBeTruthy();
    expect(cuerposPost).toHaveLength(1);
  });

  it("si la autorización cambió, la vuelve a pedir sin marcar y con el texto nuevo", async () => {
    respuestasPost.push(json(422, { detail: { errores: [{ campo: "consentimiento.version_autorizacion", mensaje: "Cambió." }] } }));
    const u = await montar();
    emitirToken();
    await llenar(u);
    await enviar(u);
    await screen.findByText(/La autorización cambió/);
    expect((screen.getByLabelText(/Texto servido finalidad uno/) as HTMLInputElement).checked).toBe(false);
    expect(vi.mocked(fetch).mock.calls.filter(([url]) => String(url).endsWith("/publico/autorizacion"))).toHaveLength(2);
  });
});

describe("campo trampa y privacidad", () => {
  it("el campo trampa no se alcanza con el teclado, va vacío y se envía", async () => {
    const u = await montar();
    emitirToken();
    await llenar(u);
    const trampa = screen.getByLabelText("Sitio web", { selector: "input" });
    expect(trampa.getAttribute("tabindex")).toBe("-1");
    expect(trampa.closest("[aria-hidden]")).toBeTruthy();
    await enviar(u);
    await waitFor(() => expect(cuerposPost).toHaveLength(1));
    expect(cuerposPost[0].cuerpo.campo_trampa).toBe("");
  });

  it("nada de lo escrito queda en el almacenamiento del navegador", async () => {
    const u = await montar();
    emitirToken();
    await llenar(u);
    await enviar(u);
    await waitFor(() => expect(onResultado).toHaveBeenCalled());
    const todo = JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage });
    for (const dato of ["Ana Ruiz", "ana@empresa.co", "Empresa", "Gerente", "Bogotá"]) expect(todo).not.toContain(dato);
    expect(localStorage.getItem(CLAVE_ENVIO)).toMatch(/^[0-9a-f-]{36}$/);
  });
});
