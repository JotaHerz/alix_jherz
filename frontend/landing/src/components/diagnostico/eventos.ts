// Eventos del embudo (REQ-9.1, 9.2): sin cookies y con un id aleatorio que dura lo que la pestaña.
// Medir nunca debe romper el cuestionario, así que ningún fallo de aquí llega a la persona.
const CLAVE_SESION = "alix-sesion";

export type TipoEvento = "visita" | "inicio" | "abandono_seccion" | "clic_agendar";

let sesionEnMemoria: string | null = null;

export function sesion(): string {
  try {
    const guardada = window.sessionStorage.getItem(CLAVE_SESION);
    if (guardada) return guardada;
    const nueva = crypto.randomUUID();
    window.sessionStorage.setItem(CLAVE_SESION, nueva);
    return nueva;
  } catch {
    sesionEnMemoria ??= crypto.randomUUID();
    return sesionEnMemoria;
  }
}

// Texto plano: con JSON, sendBeacon entre orígenes pide un preflight con credenciales que la API no permite (plan §9).
export function enviarEvento(api: string, tipo: TipoEvento, seccion?: string): void {
  try {
    const cuerpo = JSON.stringify({ tipo, sesion: sesion(), ...(seccion ? { seccion } : {}) });
    navigator.sendBeacon(`${api}/publico/eventos`, new Blob([cuerpo], { type: "text/plain" }));
  } catch {
    /* sin evento */
  }
}
