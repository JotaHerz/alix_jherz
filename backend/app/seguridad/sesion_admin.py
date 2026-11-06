"""Sesión del administrador (spec REQ-7.4, plan §6): contraseña con hash argon2 y cookie firmada con vencimiento.

Hay un solo administrador, definido por variables de entorno. Sin configuración completa nadie entra y ninguna cookie vale.
Las sesiones cerradas se recuerdan en memoria, porque la API corre en un solo proceso (ADR-004): un reinicio las olvida, y
una cookie robada y ya cerrada volvería a valer hasta vencer. Cambiar SESION_SECRETO cierra todas.
"""
import hashlib
import hmac
import secrets
import threading
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import config

COOKIE = "alix_admin"
LARGO_MINIMO_SECRETO = 32
_verificador = PasswordHasher()
_revocadas: dict[str, int] = {}      # id de la sesión → vencimiento, para poder olvidarla cuando ya no valga
_candado = threading.Lock()
MAX_VERIFICACIONES_SIMULTANEAS = 2
ESPERA_VERIFICACION_SEGUNDOS = 2.0
_verificaciones = threading.BoundedSemaphore(MAX_VERIFICACIONES_SIMULTANEAS)


class ConfiguracionInvalida(Exception):
    """El hash guardado no es un hash argon2. Lleva a un 503, no a un "contraseña incorrecta" que despiste."""


class VerificacionOcupada(Exception):
    """Hay demasiados intentos de inicio de sesión al mismo tiempo. Lleva a un 503 con Retry-After."""


def configurada() -> bool:
    return bool(config.admin_hash and config.admin_correo) and len(config.sesion_secreto) >= LARGO_MINIMO_SECRETO


def contrasena_valida(contrasena: str) -> bool:
    """Con tope: cada verificación reserva unos 64 MiB, y el límite por IP no impide que muchas IP entren a la vez.

    La espera también tiene tope: estos hilos son los mismos que atienden el registro público y el health check.
    """
    if not _verificaciones.acquire(timeout=ESPERA_VERIFICACION_SEGUNDOS):
        raise VerificacionOcupada
    try:
        return _verificador.verify(config.admin_hash, contrasena)
    except InvalidHashError as error:
        raise ConfiguracionInvalida from error
    except VerificationError:
        return False
    finally:
        _verificaciones.release()


def _ahora(ahora: datetime | None) -> int:
    return int((ahora or datetime.now(timezone.utc)).timestamp())


def _firma(carga: str) -> str:
    return hmac.new(config.sesion_secreto.encode(), f"sesion_admin|{carga}".encode(), hashlib.sha256).hexdigest()


def crear(ahora: datetime | None = None) -> str:
    vence = _ahora(ahora) + int(timedelta(hours=config.alix_sesion_horas).total_seconds())
    carga = f"{secrets.token_urlsafe(16)}.{vence}"
    return f"{carga}.{_firma(carga)}"


def _partes_validas(token: str) -> tuple[str, int] | None:
    """Solo si la firma es correcta: lo que no la pasa no se interpreta."""
    if not configurada() or token.count(".") != 2:
        return None
    carga, firma = token.rsplit(".", 1)
    if not hmac.compare_digest(firma.encode(), _firma(carga).encode()):
        return None
    id_sesion, vence = carga.split(".")
    return id_sesion, int(vence)


def valida(token: str | None, ahora: datetime | None = None) -> bool:
    partes = _partes_validas(token or "")
    if partes is None:
        return False
    id_sesion, vence = partes
    with _candado:
        return _ahora(ahora) < vence and id_sesion not in _revocadas


def revocar(token: str | None, ahora: datetime | None = None) -> None:
    partes = _partes_validas(token or "")
    if partes is None:
        return
    id_sesion, vence = partes
    momento = _ahora(ahora)
    with _candado:
        for vencida in [i for i, v in _revocadas.items() if v <= momento]:
            del _revocadas[vencida]
        _revocadas[id_sesion] = vence


def olvidar_revocadas() -> None:
    """Solo para pruebas."""
    with _candado:
        _revocadas.clear()
