"""Procesa la cola de envíos (spec REQ-5.4; plan §8): reserva corta, PDF y envío fuera de la transacción.

Clave de idempotencia = id del trabajo: si el proceso muere tras enviar, la reserva vence y el reintento no duplica el correo.
"""
import logging
from collections.abc import Callable
from datetime import timedelta, timezone

from app.informe.render import generar_pdf as _generar_pdf
from app.notificaciones.correo import (
    DatosEnvio, ErrorEnvio, Mensaje, correo_admin, correo_admin_derechos, correo_confirmar_derechos, correo_informe,
    correo_recordatorio,
)

CORREOS_DE_SOLICITUD = {"confirmar_derechos": correo_confirmar_derechos, "notificar_derechos": correo_admin_derechos}
ESPERAS_MINUTOS = (1, 5, 15)       # 3 reintentos; el cuarto fallo es definitivo
COLOMBIA = timezone(timedelta(hours=-5), "COT")      # sin horario de verano

logger = logging.getLogger(__name__)


def _armar_informe(repo, datos: DatosEnvio, generar_pdf: Callable) -> Mensaje | None:
    if datos.correo is None:         # suprimido mientras esperaba en la cola
        return None
    if datos.supresion_pendiente:    # el titular pidió borrar sus datos (REQ-8.1), aunque alguien vuelva a escribir su correo
        return None
    if not datos.mas_reciente:       # mismo correo varias veces: se envía el más reciente
        repo.marcar_reemplazado(datos.diagnostico_id)
        return None
    pdf = generar_pdf(datos.resultado, organizacion=datos.organizacion, fecha=datos.creado.astimezone(COLOMBIA).date())
    return correo_informe(datos, pdf)


def _armar(trabajo: dict, repo, generar_pdf: Callable) -> Mensaje | None:
    """None: ya no corresponde enviarlo."""
    if trabajo["tipo"] in CORREOS_DE_SOLICITUD:
        solicitud = repo.datos_solicitud(trabajo["payload"]["solicitud_id"])
        return CORREOS_DE_SOLICITUD[trabajo["tipo"]](solicitud) if solicitud and solicitud.correo else None
    datos = repo.datos_envio(trabajo["payload"]["diagnostico_id"])
    if datos is None:
        return None
    tipo = trabajo["tipo"]
    if tipo == "enviar_informe":
        return _armar_informe(repo, datos, generar_pdf)
    if tipo == "notificar_admin":
        return correo_admin(datos, trabajo["payload"].get("motivo")) if datos.correo else None
    if tipo == "recordatorio":
        vigente = datos.correo and not datos.envios_detenidos and datos.estado_agenda == "sin_agendar"
        return correo_recordatorio(datos) if vigente else None
    raise ValueError(f"Tipo de trabajo desconocido: {tipo}")


def _codigo_error(error: Exception) -> str:
    """Nunca el texto del error: podría traer el correo del titular."""
    return error.codigo if isinstance(error, ErrorEnvio) else type(error).__name__


def _registrar_fallo(repo, trabajo: dict, error: Exception) -> None:
    codigo = _codigo_error(error)
    intentos = trabajo["intentos"] + 1
    logger.warning("Trabajo %s (%s): intento %s falló con %s", trabajo["id"], trabajo["tipo"], intentos, codigo)
    if intentos <= len(ESPERAS_MINUTOS):
        repo.reprogramar_trabajo(trabajo["id"], intentos, codigo, ESPERAS_MINUTOS[intentos - 1])
    else:
        repo.dar_por_fallido(trabajo, intentos, codigo)


def procesar_siguiente(repo, proveedor, generar_pdf: Callable = _generar_pdf) -> bool:
    """Procesa un trabajo. False: no había ninguno listo."""
    trabajo = repo.reservar_trabajo()
    if trabajo is None:
        return False
    try:
        mensaje = _armar(trabajo, repo, generar_pdf)
        if mensaje is None:
            repo.marcar_omitido(trabajo["id"])
            return True
        referencia = proveedor.enviar(mensaje, f'trabajo-{trabajo["id"]}')
    except Exception as error:       # cualquier fallo de un trabajo se reintenta y no detiene la cola
        _registrar_fallo(repo, trabajo, error)
        return True
    repo.marcar_enviado(trabajo, referencia)
    return True
