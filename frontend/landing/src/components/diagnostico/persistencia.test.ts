import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ENCUESTA } from "./fixtures";
import { ESTADO_INICIAL, responder } from "./maquina";
import { borrar, CLAVE, guardar, restaurar } from "./persistencia";

const COMPLETAS = { uno: "a", dos: 3, tres: 5 };

function sembrar(datos: unknown): void {
  localStorage.setItem(CLAVE, JSON.stringify(datos));
}

beforeEach(() => localStorage.clear());
afterEach(() => localStorage.clear());

describe("recarga", () => {
  it("recupera sección y respuestas", () => {
    const estado = { ...responder(ESTADO_INICIAL, "uno", "a"), seccion: 1 };
    guardar(ENCUESTA.version, estado);
    expect(restaurar(ENCUESTA)).toMatchObject({ paso: "seccion", seccion: 1, respuestas: { uno: "a" }, errores: [] });
  });

  it("sin nada guardado devuelve null", () => {
    expect(restaurar(ENCUESTA)).toBeNull();
  });

  it("no guarda los errores", () => {
    guardar(ENCUESTA.version, { ...ESTADO_INICIAL, errores: ["uno"] });
    expect(JSON.parse(localStorage.getItem(CLAVE)!)).not.toHaveProperty("errores");
  });

  it("recupera el paso de registro si todo está respondido", () => {
    sembrar({ version: 7, paso: "registro", seccion: 2, respuestas: COMPLETAS });
    expect(restaurar(ENCUESTA)?.paso).toBe("registro");
  });
});

describe("descarte", () => {
  it("con otra versión de la encuesta descarta y borra", () => {
    guardar(ENCUESTA.version - 1, responder(ESTADO_INICIAL, "uno", "a"));
    expect(restaurar(ENCUESTA)).toBeNull();
    expect(localStorage.getItem(CLAVE)).toBeNull();
  });

  it("con un texto ilegible descarta y borra", () => {
    localStorage.setItem(CLAVE, "{no-es-json");
    expect(restaurar(ENCUESTA)).toBeNull();
    expect(localStorage.getItem(CLAVE)).toBeNull();
  });

  it.each([[null], [5], ["texto"]])("con un contenido que no es un objeto (%s) descarta", (contenido) => {
    sembrar(contenido);
    expect(restaurar(ENCUESTA)).toBeNull();
  });

  it("borrar quita lo guardado", () => {
    guardar(ENCUESTA.version, ESTADO_INICIAL);
    borrar();
    expect(localStorage.getItem(CLAVE)).toBeNull();
  });
});

describe("lo guardado no se da por bueno", () => {
  it("descarta opciones, preguntas y valores inválidos", () => {
    sembrar({ version: 7, seccion: 0, respuestas: { uno: "inventada", dos: 9, tres: "5", ajena: "x", varias: ["x", "falsa"] } });
    expect(restaurar(ENCUESTA)?.respuestas).toEqual({});
  });

  it("descarta una múltiple por encima del tope", () => {
    sembrar({ version: 7, seccion: 0, respuestas: { varias: ["x", "y", "z"] } });
    expect(restaurar(ENCUESTA)?.respuestas).toEqual({});
  });

  it.each([[99], [-1], ["1"], [null]])("con una sección imposible (%s) no se sale de la encuesta", (seccion) => {
    sembrar({ version: 7, seccion, respuestas: COMPLETAS });
    const estado = restaurar(ENCUESTA)!;
    expect(estado.seccion).toBeGreaterThanOrEqual(0);
    expect(estado.seccion).toBeLessThan(ENCUESTA.secciones.length);
  });

  it("no deja adelante de una obligatoria sin responder", () => {
    sembrar({ version: 7, seccion: 2, respuestas: { dos: 3 } });
    expect(restaurar(ENCUESTA)?.seccion).toBe(0);
  });

  it("no acepta el registro con respuestas incompletas", () => {
    sembrar({ version: 7, paso: "registro", seccion: 2, respuestas: { uno: "a", dos: 3 } });
    expect(restaurar(ENCUESTA)).toMatchObject({ paso: "seccion", seccion: 2 });
  });
});

describe("sin almacenamiento disponible", () => {
  it("no rompe al guardar, leer ni borrar", () => {
    vi.spyOn(window, "localStorage", "get").mockImplementation(() => {
      throw new Error("bloqueado");
    });
    expect(() => guardar(7, ESTADO_INICIAL)).not.toThrow();
    expect(restaurar(ENCUESTA)).toBeNull();
    expect(() => borrar()).not.toThrow();
    vi.restoreAllMocks(); // antes de la limpieza común, que usa localStorage
  });

  it("no rompe si no queda espacio", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("sin espacio");
    });
    expect(() => guardar(7, ESTADO_INICIAL)).not.toThrow();
  });
});
