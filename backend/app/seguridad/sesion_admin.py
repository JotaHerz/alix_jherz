"""Sesión del administrador de JHERZ (REQ-7.4, plan §6: `POST /admin/login|logout`).

- Contraseña verificada contra un hash argon2 en `ADMIN_HASH`; sin hash nadie entra (falla cerrada).
- La sesión es un token aleatorio en la cookie `__Host-alix_admin` (HttpOnly, Secure, SameSite=Strict,
  Path=/). En memoria se guarda solo su sha256: un proceso (ADR-004), el cierre de sesión la invalida
  de verdad y un reinicio obliga a entrar de nuevo.
- El límite de intentos (5 cada 15 min por IP) lo aplica el router con `LimitePorIP`.

Generar el hash (pide la contraseña sin dejarla en el historial):
    python -m app.seguridad.sesion_admin
y guardarlo en `.env` entre comillas simples: ADMIN_HASH='$argon2id$...'
"""
import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import config

COOKIE = "__Host-alix_admin"
_hasher = PasswordHasher()
_hash_senuelo: str | None = None


def _senuelo() -> str:
    """Hash de relleno: con un usuario equivocado igual se gasta el tiempo de una verificación."""
    global _hash_senuelo
    if _hash_senuelo is None:
        _hash_senuelo = _hasher.hash(secrets.token_urlsafe(16))
    return _hash_senuelo


def credenciales_validas(usuario: str, contrasena: str, usuario_esperado: str | None = None,
                         hash_esperado: str | None = None) -> bool:
    usuario_esperado = config.admin_usuario if usuario_esperado is None else usuario_esperado
    hash_esperado = config.admin_hash if hash_esperado is None else hash_esperado
    usuario_ok = hmac.compare_digest(usuario.strip().encode(), usuario_esperado.encode())
    try:
        clave_ok = _hasher.verify(hash_esperado or _senuelo(), contrasena)
    except (VerificationError, InvalidHashError):
        clave_ok = False
    return bool(hash_esperado) and usuario_ok and clave_ok


@dataclass
class _Sesion:
    usuario: str
    vence: float


class SesionesAdmin:
    def __init__(self, horas: int | None = None, reloj=time.monotonic):
        self.duracion_s = (horas or config.admin_sesion_horas) * 3600
        self.reloj = reloj
        self._sesiones: dict[str, _Sesion] = {}
        self._candado = threading.Lock()

    @staticmethod
    def _huella(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def abrir(self, usuario: str) -> str:
        token = secrets.token_urlsafe(32)
        with self._candado:
            ahora = self.reloj()
            self._sesiones = {k: s for k, s in self._sesiones.items() if s.vence > ahora}
            self._sesiones[self._huella(token)] = _Sesion(usuario, ahora + self.duracion_s)
        return token

    def usuario(self, token: str | None) -> str | None:
        if not token:
            return None
        with self._candado:
            sesion = self._sesiones.get(self._huella(token))
            if sesion is None or sesion.vence <= self.reloj():
                return None
            return sesion.usuario

    def cerrar(self, token: str | None) -> None:
        if token:
            with self._candado:
                self._sesiones.pop(self._huella(token), None)


def _generar_hash() -> int:
    from getpass import getpass
    clave = getpass("Contraseña del administrador: ")
    if len(clave) < 12:
        print("Usa al menos 12 caracteres.")
        return 1
    if getpass("Repítela: ") != clave:
        print("No coinciden.")
        return 1
    print(f"ADMIN_HASH='{_hasher.hash(clave)}'")
    return 0


if __name__ == "__main__":
    raise SystemExit(_generar_hash())
