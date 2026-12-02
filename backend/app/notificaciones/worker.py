"""Worker del outbox (plan §8): un hilo en el mismo contenedor procesa `trabajos` cada 20 s.

Cada trabajo se toma con `FOR UPDATE SKIP LOCKED` dentro de una transacción que dura lo que dura
el envío: si el proceso muere a mitad, el trabajo vuelve solo a estar disponible.
Fallo ⇒ reintento a 1, 5 y 15 min (REQ-5.4: 3 reintentos con espera creciente); al cuarto fallo
de `enviar_informe` ⇒ `informe_no_entregado` + aviso al administrador.
Una vez al día (`ProgramadorDiario`) encola el recordatorio único de agenda (REQ-6.3).
Logs: solo id y tipo del trabajo (Ley 1581).
"""
import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from app import metodologia
from app.config import config
from app.notificaciones import mensajes
from app.notificaciones.correo import ErrorEnvio, Proveedor, Resend

ESPERAS_MIN = (1, 5, 15)
log = logging.getLogger(__name__)


def pdf_del_diagnostico(datos: dict) -> bytes:
    from app.informe.generar import html, pdf      # WeasyPrint: solo en Docker
    return pdf(html(datos["resultado"], datos["creado"],
                    {"nombre": datos["nombre"], "organizacion": datos["organizacion"]}, str(datos["id"])))


@dataclass
class Servicios:
    proveedor: Proveedor
    generar_pdf: Callable[[dict], bytes] = pdf_del_diagnostico


def _enviar_informe(trabajo, datos: dict | None, s: Servicios) -> None:
    if datos is None or datos["suprimido"]:          # titular suprimido (REQ-8.2): no se envía
        return
    s.proveedor.enviar(mensajes.informe(datos, s.generar_pdf(datos)))
    trabajo.marcar_informe(datos["id"], "entregado")


def _notificar_admin(trabajo, datos: dict | None, s: Servicios) -> None:
    if datos is None:
        return
    s.proveedor.enviar(mensajes.aviso_admin(datos, trabajo.payload.get("motivo", "registro")))


def _recordatorio(trabajo, datos: dict | None, s: Servicios) -> None:
    """Se revisa al enviar: si agendó o pidió supresión entre el encolado y el envío, no sale."""
    if datos is None or datos["suprimido"] or datos["estado_agenda"] != "sin_agendar":
        return
    s.proveedor.enviar(mensajes.recordatorio(datos))


def _acuse_derechos(trabajo, solicitud: dict | None, s: Servicios) -> None:
    if solicitud is None:
        return
    s.proveedor.enviar(mensajes.acuse_derechos(solicitud))


def _aviso_derechos(trabajo, solicitud: dict | None, s: Servicios) -> None:
    if solicitud is None:
        return
    s.proveedor.enviar(mensajes.aviso_derechos(solicitud))


MANEJADORES = {"enviar_informe": _enviar_informe, "notificar_admin": _notificar_admin,
               "recordatorio": _recordatorio, "acuse_derechos": _acuse_derechos,
               "aviso_derechos": _aviso_derechos}


def _datos(repo, payload: dict) -> dict | None:
    """Los trabajos de derechos (T14) llevan `solicitud_id`; los demás, `diagnostico_id`."""
    if "solicitud_id" in payload:
        return repo.solicitud_titular(payload["solicitud_id"])
    return repo.datos_diagnostico(payload.get("diagnostico_id"))


class ProgramadorDiario:
    """Dispara una vez por día UTC, a partir de `hora_utc` (REQ-6.3). El reloj lo pasa quien llama."""

    def __init__(self, hora_utc: int | None = None):
        self.hora_utc = config.alix_hora_recordatorio_utc if hora_utc is None else hora_utc
        self.ultimo_dia = None

    def toca(self, ahora: datetime) -> bool:
        if ahora.hour < self.hora_utc or ahora.date() == self.ultimo_dia:
            return False
        self.ultimo_dia = ahora.date()
        return True


def tarea_diaria(repo, ahora: datetime) -> int:
    """Encola los recordatorios pendientes (único por diagnóstico). Devuelve cuántos encoló."""
    finalidad = metodologia.consentimiento()["finalidad_contacto_comercial"]
    encolados = repo.encolar_recordatorios(ahora, config.alix_dias_recordatorio, finalidad)
    log.info("Recordatorios encolados: %s", encolados)
    return encolados


def _error(e: Exception) -> str:
    """Texto para trabajos.ultimo_error, sin datos personales."""
    return str(e)[:200] if isinstance(e, ErrorEnvio) else type(e).__name__


def procesar_uno(repo, s: Servicios) -> bool:
    """Procesa el siguiente trabajo vencido. False si no había ninguno."""
    with repo.siguiente_trabajo() as trabajo:
        if trabajo is None:
            return False
        diagnostico_id = trabajo.payload.get("diagnostico_id")
        try:
            manejador = MANEJADORES[trabajo.tipo]
            manejador(trabajo, _datos(repo, trabajo.payload), s)
            trabajo.hecho()
            log.info("Trabajo %s (%s) hecho", trabajo.id, trabajo.tipo)
        except Exception as e:                       # cualquier falla se reintenta; nada se pierde
            intento = trabajo.intentos + 1
            if intento <= len(ESPERAS_MIN):
                trabajo.reintentar(_error(e), ESPERAS_MIN[intento - 1] * 60)
                log.warning("Trabajo %s (%s) falló (intento %s): %s", trabajo.id, trabajo.tipo, intento, _error(e))
            else:
                trabajo.fallar(_error(e))
                log.error("Trabajo %s (%s) falló definitivamente: %s", trabajo.id, trabajo.tipo, _error(e))
                if trabajo.tipo == "enviar_informe":
                    trabajo.marcar_informe(diagnostico_id, "informe_no_entregado")
                    trabajo.encolar("notificar_admin", {"diagnostico_id": diagnostico_id,
                                                        "motivo": "informe_no_entregado"})
        return True


def procesar_pendientes(repo, s: Servicios, maximo: int = 20) -> int:
    hechos = 0
    while hechos < maximo and procesar_uno(repo, s):
        hechos += 1
    return hechos


def iniciar(repo=None, s: Servicios | None = None, intervalo_s: float | None = None) -> threading.Event:
    """Arranca el hilo del worker y devuelve el evento para detenerlo."""
    from app.db.repositorio_publico import RepositorioPublico
    repo = repo or RepositorioPublico()
    s = s or Servicios(Resend())
    intervalo = intervalo_s or config.alix_worker_intervalo_s
    detener = threading.Event()
    diario = ProgramadorDiario()

    def bucle():
        while not detener.is_set():
            try:
                ahora = datetime.now(timezone.utc)
                if diario.toca(ahora):
                    tarea_diaria(repo, ahora)
                procesar_pendientes(repo, s)
            except Exception as e:                   # p. ej. la BD no responde: se reintenta en el próximo ciclo
                log.error("Worker: %s", type(e).__name__)
            detener.wait(intervalo)

    threading.Thread(target=bucle, name="alix-worker", daemon=True).start()
    log.info("Worker del outbox iniciado (cada %s s)", intervalo)
    return detener
