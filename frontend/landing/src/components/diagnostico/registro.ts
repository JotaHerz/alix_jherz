// Registro y resultado (REQ-3.x, 4.1, 6.1), sin React. Los datos personales viven solo en memoria: nunca en localStorage.
import type { Respuestas } from "./tipos";

export interface Finalidad {
  id: string;
  obligatoria: boolean;
  texto: string;
}

export interface Autorizacion {
  version: string;
  politica_url: string;
  finalidades: Finalidad[];
}

export interface DatosRegistro {
  nombre: string;
  correo: string;
  organizacion: string;
  cargo: string;
  ciudad: string;
  telefono: string;
}

export interface Dimension {
  dimension: string;
  nombre: string;
  puntaje: number;
  nivel: number;
}

export interface Resultado {
  diagnostico_id: string;
  indice: number;
  nivel: number;
  nombre_nivel: string;
  dimensiones: Dimension[];
  bloqueantes: Array<{ nombre: string; nivel: string }>;
  mensaje_bloqueantes: string | null;
  url_agenda: string | null;
}

export const FINALIDAD_INFORME = "informe";
export const FINALIDAD_CONTENIDO = "contenido";
export const CAMPO_AUTORIZACION = "acepta_informe_contacto";
export const AUTORIZACION_NECESARIA = "Necesitamos su autorización para enviarle el informe.";
const OBLIGATORIO = "Este dato es obligatorio.";
const CORREO = /^[^@\s]+@[^@\s]+\.[^@\s]+$/; // la misma regla del servidor, que es la autoridad
const LARGOS: Record<keyof DatosRegistro, number> = { nombre: 200, correo: 254, organizacion: 200, cargo: 200, ciudad: 200, telefono: 30 };

export const DATOS_VACIOS: DatosRegistro = { nombre: "", correo: "", organizacion: "", cargo: "", ciudad: "", telefono: "" };

export type Errores = Partial<Record<keyof DatosRegistro | typeof CAMPO_AUTORIZACION, string>>;

export function validar(datos: DatosRegistro, aceptaInforme: boolean): Errores {
  const errores: Errores = {};
  for (const campo of Object.keys(LARGOS) as Array<keyof DatosRegistro>) {
    const valor = datos[campo].trim();
    if (!valor && campo !== "telefono") errores[campo] = OBLIGATORIO;
    else if (valor.length > LARGOS[campo]) errores[campo] = "Este dato es demasiado largo.";
  }
  if (!errores.correo && !CORREO.test(datos.correo.trim())) errores.correo = "Escriba un correo válido.";
  if (!aceptaInforme) errores[CAMPO_AUTORIZACION] = AUTORIZACION_NECESARIA;
  return errores;
}

export interface Envio {
  respuestas: Respuestas;
  datos: DatosRegistro;
  aceptaContenido: boolean;
  version: string;
  token: string;
  trampa: string;
}

// Las respuestas viajan solo aquí y el resultado lo calcula el servidor (REQ-3.8).
export function armarCuerpo(envio: Envio): object {
  const { telefono, ...resto } = envio.datos;
  const registro = Object.fromEntries(Object.entries(resto).map(([k, v]) => [k, v.trim()]));
  return {
    respuestas: envio.respuestas,
    registro: { ...registro, ...(telefono.trim() ? { telefono: telefono.trim() } : {}) },
    consentimiento: { acepta_informe_contacto: true, acepta_contenido: envio.aceptaContenido, version_autorizacion: envio.version },
    turnstile_token: envio.token,
    campo_trampa: envio.trampa,
  };
}

export type RespuestaEnvio =
  | { tipo: "resultado"; resultado: Resultado }
  | { tipo: "rechazo"; campos: Errores; general: string | null; claveUsada: boolean; versionVieja: boolean };

const SIN_CONEXION = "No pudimos enviar sus datos. Revise su conexión e intente de nuevo. No se perdió nada.";

function rechazo(general: string | null, parcial: Partial<Extract<RespuestaEnvio, { tipo: "rechazo" }>> = {}): RespuestaEnvio {
  return { tipo: "rechazo", campos: {}, general, claveUsada: false, versionVieja: false, ...parcial };
}

function interpretarRechazo(cuerpo: unknown): RespuestaEnvio {
  const lista = (cuerpo as { detail?: { errores?: unknown } } | null)?.detail?.errores;
  if (!Array.isArray(lista) || lista.length === 0) return rechazo(SIN_CONEXION);
  const campos: Errores = {};
  const generales: string[] = [];
  let claveUsada = false;
  let versionVieja = false;
  for (const { campo, mensaje } of lista as Array<{ campo: string | null; mensaje: string }>) {
    const hoja = campo?.split(".").at(-1) ?? "";
    if (campo === "Idempotency-Key") claveUsada = true;
    else if (hoja === "version_autorizacion") versionVieja = true;
    else if (campo?.startsWith("registro.") && hoja in LARGOS) campos[hoja as keyof DatosRegistro] = mensaje;
    else if (hoja === CAMPO_AUTORIZACION) campos[CAMPO_AUTORIZACION] = mensaje;
    else generales.push(mensaje);
  }
  if (claveUsada) generales.push("No pudimos procesar el envío anterior. Revise sus datos e intente de nuevo.");
  if (versionVieja) generales.push("La autorización cambió. Léala de nuevo y confirme.");
  return rechazo(generales[0] ?? null, { campos, claveUsada, versionVieja });
}

export async function enviarDiagnostico(api: string, clave: string, cuerpo: object): Promise<RespuestaEnvio> {
  let respuesta: Response;
  try {
    respuesta = await fetch(`${api}/publico/diagnosticos`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": clave },
      body: JSON.stringify(cuerpo),
    });
  } catch {
    return rechazo(SIN_CONEXION);
  }
  let datos: unknown = null;
  try {
    datos = await respuesta.json();
  } catch {
    /* un error sin cuerpo legible se trata abajo */
  }
  // 409: la misma clave con los mismos datos, es decir, un reintento de algo que ya se guardó (REQ-3.11).
  if ((respuesta.status === 201 || respuesta.status === 409) && datos) return { tipo: "resultado", resultado: datos as Resultado };
  return interpretarRechazo(datos);
}

// Prellena Cal.com y asocia la cita (REQ-6.1). Este botón no verifica el correo: el de agendar del correo sí.
export function urlAgenda(base: string, datos: DatosRegistro, diagnosticoId: string): string {
  const url = new URL(base);
  url.searchParams.set("name", datos.nombre.trim());
  url.searchParams.set("email", datos.correo.trim());
  url.searchParams.set("metadata[diagnostico_id]", diagnosticoId);
  return url.href;
}
