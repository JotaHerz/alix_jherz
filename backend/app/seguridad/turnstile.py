"""Verificación de Cloudflare Turnstile (spec REQ-3.7). Si no se puede verificar, no deja pasar a nadie.

No envía `remoteip`: es opcional, y así la IP del visitante no sale hacia otro proveedor.
"""
import logging

import httpx

from app.config import config

URL_VERIFICACION = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TIEMPO_MAXIMO_SEGUNDOS = 5.0
ERRORES_DEL_TOKEN = {"invalid-input-response", "timeout-or-duplicate", "missing-input-response"}

logger = logging.getLogger(__name__)


class TurnstileNoDisponible(Exception):
    """Falló la configuración, la red o Cloudflare: no es culpa del visitante."""


def _consultar(token: str, secreto: str, cliente: httpx.Client) -> dict:
    try:
        datos = cliente.post(URL_VERIFICACION, data={"secret": secreto, "response": token},
                             timeout=TIEMPO_MAXIMO_SEGUNDOS).json()
    except (httpx.HTTPError, ValueError):
        raise TurnstileNoDisponible("No se pudo consultar Turnstile.") from None
    if not isinstance(datos, dict):
        raise TurnstileNoDisponible("Turnstile respondió algo inesperado.")
    return datos


def verificar(token: str, secreto: str | None = None, cliente: httpx.Client | None = None) -> bool:
    """True si el token es válido; False si es inválido o ya se usó. Lanza TurnstileNoDisponible si no se puede saber."""
    secreto = config.turnstile_secreto if secreto is None else secreto
    if not secreto:
        logger.error("TURNSTILE_SECRETO no está configurado.")
        raise TurnstileNoDisponible("Turnstile sin configurar.")
    if cliente is not None:
        datos = _consultar(token, secreto, cliente)
    else:
        with httpx.Client() as propio:
            datos = _consultar(token, secreto, propio)
    if datos.get("success") is True:
        return True
    codigos = set(datos.get("error-codes") or [])
    if codigos - ERRORES_DEL_TOKEN:
        logger.error("Turnstile rechazó la verificación: %s", sorted(codigos))
        raise TurnstileNoDisponible("Turnstile rechazó la verificación.")
    return False
