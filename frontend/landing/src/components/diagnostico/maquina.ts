// Máquina de estados del cuestionario, sin React ni navegador. T17 agrega enviando, resultado y error.
import type { Encuesta, Pregunta, Respuesta, Respuestas } from "./tipos";

export interface Estado {
  paso: "seccion" | "registro";
  seccion: number;
  respuestas: Respuestas;
  errores: string[]; // ids de las preguntas obligatorias sin responder
}

export const ESTADO_INICIAL: Estado = { paso: "seccion", seccion: 0, respuestas: {}, errores: [] };

export function estaVacia(valor: Respuesta | undefined): boolean {
  return valor === undefined || valor === "" || (Array.isArray(valor) && valor.length === 0);
}

// Igual que en el servidor: es obligatoria salvo que diga lo contrario. El servidor es la autoridad.
export function esObligatoria(pregunta: Pregunta): boolean {
  return pregunta.obligatoria !== false;
}

function sinError(errores: string[], preguntaId: string): string[] {
  return errores.filter((id) => id !== preguntaId);
}

export function responder(estado: Estado, preguntaId: string, valor: Respuesta): Estado {
  return { ...estado, respuestas: { ...estado.respuestas, [preguntaId]: valor }, errores: sinError(estado.errores, preguntaId) };
}

// Selección múltiple: quitar siempre se puede; agregar, solo hasta el tope que declara la pregunta.
export function alternar(estado: Estado, pregunta: Pregunta, opcionId: string): Estado {
  const actuales = (estado.respuestas[pregunta.id] as string[] | undefined) ?? [];
  if (actuales.includes(opcionId)) return responder(estado, pregunta.id, actuales.filter((id) => id !== opcionId));
  if (pregunta.max_opciones !== undefined && actuales.length >= pregunta.max_opciones) return estado;
  return responder(estado, pregunta.id, [...actuales, opcionId]);
}

export function faltantes(estado: Estado, encuesta: Encuesta, seccion: number): string[] {
  return encuesta.secciones[seccion].preguntas
    .filter((p) => esObligatoria(p) && estaVacia(estado.respuestas[p.id]))
    .map((p) => p.id);
}

export function avanzar(estado: Estado, encuesta: Encuesta): Estado {
  if (estado.paso !== "seccion") return estado;
  const errores = faltantes(estado, encuesta, estado.seccion);
  if (errores.length > 0) return { ...estado, errores };
  const siguiente = estado.seccion + 1;
  if (siguiente >= encuesta.secciones.length) return { ...estado, paso: "registro", errores: [] };
  return { ...estado, seccion: siguiente, errores: [] };
}

export function volver(estado: Estado): Estado {
  if (estado.paso === "registro") return { ...estado, paso: "seccion", errores: [] };
  return { ...estado, seccion: Math.max(0, estado.seccion - 1), errores: [] };
}

export function progreso(estado: Estado, encuesta: Encuesta): { seccion: number; total: number; porcentaje: number } {
  const total = encuesta.secciones.length;
  if (estado.paso === "registro") return { seccion: total, total, porcentaje: 100 };
  return { seccion: estado.seccion + 1, total, porcentaje: Math.round((estado.seccion / total) * 100) };
}

// Lo que T17 envía: solo preguntas de esta encuesta, con [] en la múltiple sin selección.
export function respuestasParaEnviar(estado: Estado, encuesta: Encuesta): Respuestas {
  const salida: Respuestas = {};
  for (const seccion of encuesta.secciones) {
    for (const pregunta of seccion.preguntas) {
      const valor = estado.respuestas[pregunta.id];
      if (valor !== undefined) salida[pregunta.id] = valor;
      else if (pregunta.tipo === "multiple") salida[pregunta.id] = [];
    }
  }
  return salida;
}
