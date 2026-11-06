// Conserva el avance al recargar (REQ-2.7). Solo respuestas de la encuesta: nunca datos personales.
// El almacenamiento puede fallar (modo privado, sitio bloqueado): entonces el cuestionario funciona sin guardar.
import { ESTADO_INICIAL, type Estado, faltantes } from "./maquina";
import type { Encuesta, Pregunta, Respuesta, Respuestas } from "./tipos";

export const CLAVE = "alix-diagnostico-v3";
export const CLAVE_ENVIO = "alix-diagnostico-clave";

let claveEnMemoria: string | null = null;

function almacen(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export function guardar(version: number, estado: Estado): void {
  try {
    const { paso, seccion, respuestas } = estado;
    almacen()?.setItem(CLAVE, JSON.stringify({ version, paso, seccion, respuestas }));
  } catch {
    /* sin espacio o bloqueado: se sigue sin guardar */
  }
}

export function borrar(): void {
  try {
    almacen()?.removeItem(CLAVE);
    almacen()?.removeItem(CLAVE_ENVIO);
  } catch {
    /* nada que borrar */
  }
  claveEnMemoria = null;
}

// Idempotency-Key: un id aleatorio, sin datos personales. Se conserva al recargar para que repetir el mismo envío no cree otro diagnóstico.
export function claveEnvio(): string {
  try {
    const guardada = almacen()?.getItem(CLAVE_ENVIO);
    if (guardada) return guardada;
  } catch {
    /* se sigue con la de memoria */
  }
  return nuevaClaveEnvio(claveEnMemoria ?? undefined);
}

export function nuevaClaveEnvio(clave: string = crypto.randomUUID()): string {
  claveEnMemoria = clave;
  try {
    almacen()?.setItem(CLAVE_ENVIO, clave);
  } catch {
    /* queda en memoria */
  }
  return clave;
}

function esValida(pregunta: Pregunta, valor: unknown, encuesta: Encuesta): valor is Respuesta {
  const ids = new Set((pregunta.opciones ?? []).map((o) => o.id));
  if (pregunta.tipo === "escala") return typeof valor === "number" && String(valor) in encuesta.escala;
  if (pregunta.tipo === "seleccion") return typeof valor === "string" && ids.has(valor);
  return Array.isArray(valor) && valor.every((v) => ids.has(v)) && valor.length <= (pregunta.max_opciones ?? Infinity);
}

function respuestasValidas(guardadas: unknown, encuesta: Encuesta): Respuestas {
  const salida: Respuestas = {};
  if (typeof guardadas !== "object" || guardadas === null) return salida;
  for (const seccion of encuesta.secciones) {
    for (const pregunta of seccion.preguntas) {
      const valor = (guardadas as Record<string, unknown>)[pregunta.id];
      if (esValida(pregunta, valor, encuesta)) salida[pregunta.id] = valor;
    }
  }
  return salida;
}

// Lo guardado no se da por bueno: pudo editarse a mano o venir de otra publicación del sitio.
export function restaurar(encuesta: Encuesta): Estado | null {
  let guardado: { version?: unknown; paso?: unknown; seccion?: unknown; respuestas?: unknown };
  try {
    const texto = almacen()?.getItem(CLAVE);
    if (!texto) return null;
    guardado = JSON.parse(texto);
  } catch {
    borrar();
    return null;
  }
  if (typeof guardado !== "object" || guardado === null || guardado.version !== encuesta.version) {
    borrar(); // REQ-2.7, plan §9: si cambió la encuesta, las respuestas ya no corresponden
    return null;
  }
  const respuestas = respuestasValidas(guardado.respuestas, encuesta);
  const ultima = encuesta.secciones.length - 1;
  const pedida = Number.isInteger(guardado.seccion) ? (guardado.seccion as number) : 0;
  const estado: Estado = { ...ESTADO_INICIAL, respuestas, seccion: Math.min(Math.max(pedida, 0), ultima) };
  // No puede quedar adelante de una sección obligatoria sin responder.
  for (let i = 0; i < estado.seccion; i++) {
    if (faltantes(estado, encuesta, i).length > 0) return { ...estado, seccion: i };
  }
  const completa = encuesta.secciones.every((_, i) => faltantes(estado, encuesta, i).length === 0);
  return guardado.paso === "registro" && completa ? { ...estado, paso: "registro", seccion: ultima } : estado;
}
