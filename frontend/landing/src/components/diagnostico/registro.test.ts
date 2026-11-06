import { afterEach, describe, expect, it, vi } from "vitest";
import {
  armarCuerpo, AUTORIZACION_NECESARIA, CAMPO_AUTORIZACION, DATOS_VACIOS, enviarDiagnostico, urlAgenda, validar,
} from "./registro";

const DATOS = { nombre: " Ana Ruiz ", correo: " ana@empresa.co ", organizacion: "Empresa", cargo: "Gerente", ciudad: "Bogotá", telefono: "" };
const ENVIO = { respuestas: { uno: "a" }, datos: DATOS, aceptaContenido: false, version: "1.0", token: "tok", trampa: "" };

function responde(status: number, cuerpo: unknown) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(cuerpo), { status })));
}

afterEach(() => vi.unstubAllGlobals());

describe("validar", () => {
  it("todo correcto no da errores, sin teléfono", () => {
    expect(validar(DATOS, true)).toEqual({});
  });

  it("exige los obligatorios y la autorización", () => {
    const errores = validar(DATOS_VACIOS, false);
    expect(Object.keys(errores).sort()).toEqual([CAMPO_AUTORIZACION, "cargo", "ciudad", "correo", "nombre", "organizacion"].sort());
    expect(errores[CAMPO_AUTORIZACION]).toBe(AUTORIZACION_NECESARIA);
  });

  it("solo espacios cuenta como vacío", () => {
    expect(validar({ ...DATOS, nombre: "   " }, true).nombre).toBeTruthy();
  });

  it.each(["ana", "ana@", "@x.co", "ana@x", "ana x@y.co", "a@@b.co"])("rechaza el correo %s", (correo) => {
    expect(validar({ ...DATOS, correo }, true).correo).toBe("Escriba un correo válido.");
  });

  it("respeta los mismos largos del servidor", () => {
    expect(validar({ ...DATOS, telefono: "1".repeat(31) }, true).telefono).toBeTruthy();
    expect(validar({ ...DATOS, nombre: "x".repeat(201) }, true).nombre).toBeTruthy();
    expect(validar({ ...DATOS, nombre: "x".repeat(200) }, true).nombre).toBeUndefined();
  });
});

describe("armarCuerpo", () => {
  it("tiene la forma que exige la API, sin teléfono vacío ni resultado", () => {
    expect(armarCuerpo(ENVIO)).toEqual({
      respuestas: { uno: "a" },
      registro: { nombre: "Ana Ruiz", correo: "ana@empresa.co", organizacion: "Empresa", cargo: "Gerente", ciudad: "Bogotá" },
      consentimiento: { acepta_informe_contacto: true, acepta_contenido: false, version_autorizacion: "1.0" },
      turnstile_token: "tok",
      campo_trampa: "",
    });
  });

  it("incluye el teléfono si lo escribió", () => {
    const cuerpo = armarCuerpo({ ...ENVIO, datos: { ...DATOS, telefono: " 300 " } }) as { registro: { telefono?: string } };
    expect(cuerpo.registro.telefono).toBe("300");
  });

  it("no envía el texto de la autorización: el servidor lo resuelve", () => {
    expect(JSON.stringify(armarCuerpo(ENVIO))).not.toContain("texto");
  });
});

describe("enviarDiagnostico", () => {
  it("envía la clave de idempotencia y solo lo necesario", async () => {
    responde(201, { diagnostico_id: "d", indice: 50 });
    await enviarDiagnostico("https://api", "clave-1", {});
    const [url, opciones] = vi.mocked(fetch).mock.calls[0] as [string, RequestInit];
    expect(url).toBe("https://api/publico/diagnosticos");
    expect(opciones.headers).toEqual({ "Content-Type": "application/json", "Idempotency-Key": "clave-1" });
    expect(opciones.credentials).toBeUndefined();
  });

  it.each([201, 409])("con %i entrega el resultado", async (status) => {
    responde(status, { diagnostico_id: "d", indice: 50 });
    expect(await enviarDiagnostico("a", "c", {})).toMatchObject({ tipo: "resultado", resultado: { indice: 50 } });
  });

  it("ubica el error de correo junto al campo", async () => {
    responde(422, { detail: { errores: [{ campo: "registro.correo", mensaje: "Escriba un correo válido." }] } });
    expect(await enviarDiagnostico("a", "c", {})).toMatchObject({ campos: { correo: "Escriba un correo válido." }, general: null });
  });

  it("ubica el rechazo de autorización", async () => {
    responde(422, { detail: { errores: [{ campo: "consentimiento.acepta_informe_contacto", mensaje: AUTORIZACION_NECESARIA }] } });
    expect(await enviarDiagnostico("a", "c", {})).toMatchObject({ campos: { [CAMPO_AUTORIZACION]: AUTORIZACION_NECESARIA } });
  });

  it("el límite de 3 por correo queda junto al correo", async () => {
    responde(429, { detail: { errores: [{ campo: "registro.correo", mensaje: "Este correo ya alcanzó el máximo." }] } });
    expect(await enviarDiagnostico("a", "c", {})).toMatchObject({ campos: { correo: "Este correo ya alcanzó el máximo." } });
  });

  it("muestra como general lo que no es de un campo", async () => {
    responde(422, { detail: { errores: [{ campo: "turnstile_token", mensaje: "No pudimos confirmar." }] } });
    expect(await enviarDiagnostico("a", "c", {})).toMatchObject({ general: "No pudimos confirmar." });
  });

  it("señala una clave ya usada con otros datos", async () => {
    responde(422, { detail: { errores: [{ campo: "Idempotency-Key", mensaje: "Esta clave ya se usó." }] } });
    const r = await enviarDiagnostico("a", "c", {});
    expect(r).toMatchObject({ claveUsada: true });
    expect(r).toHaveProperty("general", expect.stringContaining("intente de nuevo"));
  });

  it("señala una autorización vencida", async () => {
    responde(422, { detail: { errores: [{ campo: "consentimiento.version_autorizacion", mensaje: "Cambió." }] } });
    expect(await enviarDiagnostico("a", "c", {})).toMatchObject({ versionVieja: true });
  });

  it("sin red o con un error ilegible da un mensaje general", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("sin red"); }));
    expect(await enviarDiagnostico("a", "c", {})).toHaveProperty("general", expect.stringContaining("conexión"));
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<html>", { status: 502 })));
    expect(await enviarDiagnostico("a", "c", {})).toHaveProperty("general", expect.stringContaining("conexión"));
  });
});

describe("urlAgenda", () => {
  it("prellena y codifica nombre, correo y diagnóstico", () => {
    const url = new URL(urlAgenda("https://cal.com/jherz/devolucion", { ...DATOS, nombre: "Ana & Cía" }, "d-1"));
    expect(url.searchParams.get("name")).toBe("Ana & Cía");
    expect(url.searchParams.get("email")).toBe("ana@empresa.co");
    expect(url.searchParams.get("metadata[diagnostico_id]")).toBe("d-1");
  });

  it("conserva los parámetros de la URL configurada", () => {
    expect(new URL(urlAgenda("https://cal.com/x?duration=30", DATOS, "d")).searchParams.get("duration")).toBe("30");
  });
});
