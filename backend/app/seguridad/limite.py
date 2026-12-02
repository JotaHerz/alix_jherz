"""Límite de envíos por IP (REQ-3.7): ventana deslizante en memoria.

Un solo proceso (un contenedor en Render, ADR-004): no hace falta Redis. La IP se guarda solo
como huella sha256 en memoria y nunca se persiste ni se registra (Ley 1581).
"""
import hashlib
import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from app.config import config


def ip_cliente(request: Request) -> str | None:
    """IP del cliente. Detrás del proxy de Render se usa X-Forwarded-For solo si se confía en él."""
    if config.alix_confiar_proxy and (reenviada := request.headers.get("x-forwarded-for")):
        return reenviada.split(",")[0].strip()
    return request.client.host if request.client else None


class LimitePorIP:
    def __init__(self, maximo: int | None = None, ventana_s: int | None = None, reloj=time.monotonic):
        self.maximo = maximo or config.alix_limite_registros
        self.ventana_s = ventana_s or config.alix_limite_ventana_s
        self.reloj = reloj
        self._envios: dict[str, deque] = defaultdict(deque)
        self._candado = threading.Lock()

    def permitir(self, ip: str | None) -> tuple[bool, int]:
        """(permitido, segundos para reintentar). Cuenta el envío si se permite."""
        clave = hashlib.sha256((ip or "desconocida").encode()).hexdigest()
        ahora = self.reloj()
        with self._candado:
            envios = self._envios[clave]
            while envios and ahora - envios[0] >= self.ventana_s:
                envios.popleft()
            if len(envios) >= self.maximo:
                return False, max(1, int(self.ventana_s - (ahora - envios[0])) + 1)
            envios.append(ahora)
            return True, 0
