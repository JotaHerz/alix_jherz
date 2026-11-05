import { describe, expect, it } from "vitest";
import { ENCUESTA } from "./fixtures";
import { alternar, avanzar, ESTADO_INICIAL, faltantes, progreso, responder, respuestasParaEnviar, volver } from "./maquina";

const conUno = responder(ESTADO_INICIAL, "uno", "a");
const VARIAS = ENCUESTA.secciones[0].preguntas[1];

describe("avance", () => {
  it("empieza en la primera sección", () => {
    expect(ESTADO_INICIAL).toMatchObject({ paso: "seccion", seccion: 0 });
  });

  it("avanza con las obligatorias respondidas", () => {
    expect(avanzar(conUno, ENCUESTA).seccion).toBe(1);
  });

  it("no avanza sin una obligatoria y la señala", () => {
    const estado = avanzar(ESTADO_INICIAL, ENCUESTA);
    expect(estado.seccion).toBe(0);
    expect(estado.errores).toEqual(["uno"]);
  });

  it("responder quita solo el error de esa pregunta", () => {
    const conErrores = { ...ESTADO_INICIAL, errores: ["uno", "otra"] };
    expect(responder(conErrores, "uno", "a").errores).toEqual(["otra"]);
  });

  it("tras la última sección pasa al registro", () => {
    let estado = avanzar(conUno, ENCUESTA);
    estado = avanzar(responder(estado, "dos", 3), ENCUESTA);
    estado = avanzar(responder(estado, "tres", 5), ENCUESTA);
    expect(estado.paso).toBe("registro");
  });

  it("en el registro avanzar no hace nada", () => {
    const registro = { ...conUno, paso: "registro" as const };
    expect(avanzar(registro, ENCUESTA)).toBe(registro);
  });
});

describe("volver", () => {
  it("regresa sin perder respuestas y limpia los errores", () => {
    const enDos = avanzar(conUno, ENCUESTA);
    const fallido = avanzar(enDos, ENCUESTA);
    expect(fallido.errores).toEqual(["dos"]);
    const atras = volver(fallido);
    expect(atras.seccion).toBe(0);
    expect(atras.respuestas).toEqual({ uno: "a" });
    expect(atras.errores).toEqual([]);
  });

  it("en la primera sección se queda ahí", () => {
    expect(volver(ESTADO_INICIAL).seccion).toBe(0);
  });

  it("desde el registro vuelve a la última sección", () => {
    const registro = { ...conUno, paso: "registro" as const, seccion: 2 };
    expect(volver(registro)).toMatchObject({ paso: "seccion", seccion: 2 });
  });
});

describe("selección múltiple", () => {
  it("sin selección no bloquea el avance", () => {
    expect(faltantes(conUno, ENCUESTA, 0)).toEqual([]);
  });

  it("agrega y quita", () => {
    const con = alternar(ESTADO_INICIAL, VARIAS, "x");
    expect(con.respuestas.varias).toEqual(["x"]);
    expect(alternar(con, VARIAS, "x").respuestas.varias).toEqual([]);
  });

  it("no pasa del tope que declara la pregunta", () => {
    let estado = alternar(alternar(ESTADO_INICIAL, VARIAS, "x"), VARIAS, "y");
    estado = alternar(estado, VARIAS, "z");
    expect(estado.respuestas.varias).toEqual(["x", "y"]);
  });

  it("una obligatoria vacía cuenta como faltante", () => {
    const encuesta = { ...ENCUESTA, secciones: [{ titulo: "S", preguntas: [{ ...VARIAS, obligatoria: true }] }] };
    expect(faltantes(alternar(alternar(ESTADO_INICIAL, VARIAS, "x"), VARIAS, "x"), encuesta, 0)).toEqual(["varias"]);
  });
});

describe("progreso", () => {
  it("indica sección y porcentaje", () => {
    expect(progreso(ESTADO_INICIAL, ENCUESTA)).toEqual({ seccion: 1, total: 3, porcentaje: 0 });
    expect(progreso({ ...ESTADO_INICIAL, seccion: 2 }, ENCUESTA)).toEqual({ seccion: 3, total: 3, porcentaje: 67 });
    expect(progreso({ ...ESTADO_INICIAL, paso: "registro" }, ENCUESTA).porcentaje).toBe(100);
  });
});

describe("respuestas para enviar", () => {
  it("manda [] en la múltiple sin selección", () => {
    expect(respuestasParaEnviar(conUno, ENCUESTA)).toEqual({ uno: "a", varias: [] });
  });

  it("no incluye preguntas ajenas a la encuesta", () => {
    expect(respuestasParaEnviar(responder(conUno, "ajena", "x"), ENCUESTA)).not.toHaveProperty("ajena");
  });
});
