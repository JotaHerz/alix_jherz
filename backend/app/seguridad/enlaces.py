"""Enlaces firmados de los correos (spec REQ-5.8-5.10, plan §7): HMAC sobre propósito, id y expiración.

Abrir el enlace (GET) nunca cambia nada; eso lo hace un POST desde un botón explícito.
Firmar es determinista: un reintento del mismo correo produce el mismo enlace, y Resend exige el mismo contenido por clave.
"""
import base64
import binascii
import hashlib
import hmac
from datetime import datetime, timezone

from app.config import config

VIGENCIA_CORREOS_DIAS = 30     # [SUPUESTO] del plan §7 para los botones de los correos
VIGENCIA_CONFIRMACION_DIAS = 7 # [SUPUESTO] del plan §7 para confirmar una solicitud de derechos
_SEPARADOR = "|"


class EnlaceInvalido(Exception):
    """Alterado, vencido, de otro propósito o sin secreto configurado. No se distingue cuál, a propósito."""


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).decode().rstrip("=")


def _de_b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto.encode("ascii") + b"=" * (-len(texto) % 4))


def _firma(carga: str, secreto: str) -> str:
    return _b64(hmac.new(secreto.encode(), carga.encode(), hashlib.sha256).digest())


def firmar(proposito: str, recurso_id: str, expira: datetime) -> str:
    if not config.enlaces_secreto:
        raise ValueError("ENLACES_SECRETO no está configurado.")
    carga = _b64(_SEPARADOR.join((proposito, recurso_id, str(int(expira.timestamp())))).encode())
    return f"{carga}.{_firma(carga, config.enlaces_secreto)}"


def verificar(token: str, proposito: str, ahora: datetime | None = None) -> str:
    """Devuelve el id del recurso o lanza EnlaceInvalido."""
    ahora = ahora or datetime.now(timezone.utc)
    if not config.enlaces_secreto or token.count(".") != 1:
        raise EnlaceInvalido
    carga, firma = token.split(".")
    if not hmac.compare_digest(firma.encode(), _firma(carga, config.enlaces_secreto).encode()):
        raise EnlaceInvalido
    try:
        token_proposito, recurso_id, expira = _de_b64(carga).decode().split(_SEPARADOR)
        vencido = ahora.timestamp() >= int(expira)
    except (ValueError, UnicodeError, binascii.Error):
        raise EnlaceInvalido from None
    if token_proposito != proposito or vencido:
        raise EnlaceInvalido
    return recurso_id
