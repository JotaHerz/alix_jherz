"""Límite por IP en memoria (spec REQ-3.7, C29). Funciona porque la API corre en un solo proceso (ADR-004)."""
import ipaddress
import threading
import time
from collections import deque
from collections.abc import Callable

IP_DESCONOCIDA = "desconocida"
PREFIJO_IPV6 = 64


def _ip_canonica(valor: str) -> str | None:
    """Una red IPv6 /64 suele ser de un solo cliente: contar cada dirección daría contadores ilimitados."""
    try:
        ip = ipaddress.ip_address(valor)
    except ValueError:
        return None
    if ip.version == 4:
        return str(ip)
    if ip.ipv4_mapped:
        return str(ip.ipv4_mapped)
    return str(ipaddress.ip_network(f"{ip}/{PREFIJO_IPV6}", strict=False))


def ip_cliente(cabeceras_xff: list[str], saltos: int, ip_conexion: str | None) -> str:
    """IP en la posición `saltos` desde la derecha: lo de la izquierda lo pudo escribir el cliente.

    Si esa posición no trae una IP válida, usa la de la conexión.
    """
    valores = [v.strip() for cabecera in cabeceras_xff for v in cabecera.split(",")]
    canonica = _ip_canonica(valores[-saltos]) if len(valores) >= saltos else None
    return canonica or (_ip_canonica(ip_conexion) or ip_conexion if ip_conexion else IP_DESCONOCIDA)


class LimitadorPorIP:
    """Ventana deslizante. Los rechazos no cuentan, así que insistir no alarga el bloqueo."""

    def __init__(self, maximo: int, ventana_segundos: int, reloj: Callable[[], float] = time.monotonic):
        self.maximo = maximo
        self.ventana_segundos = ventana_segundos
        self._reloj = reloj
        self._intentos: dict[str, deque[float]] = {}
        self._proxima_limpieza = reloj() + ventana_segundos
        self._candado = threading.Lock()

    def permitir(self, ip: str) -> bool:
        with self._candado:
            ahora = self._reloj()
            self._limpiar_si_toca(ahora)
            intentos = self._intentos.get(ip) or deque()
            self._descartar_vencidos(intentos, ahora)
            if len(intentos) >= self.maximo:
                return False
            intentos.append(ahora)
            self._intentos[ip] = intentos
            return True

    def ips_en_memoria(self) -> int:
        return len(self._intentos)

    def _descartar_vencidos(self, intentos: deque[float], ahora: float) -> None:
        while intentos and intentos[0] <= ahora - self.ventana_segundos:
            intentos.popleft()

    def _limpiar_si_toca(self, ahora: float) -> None:
        if ahora < self._proxima_limpieza:
            return
        for ip in list(self._intentos):
            self._descartar_vencidos(self._intentos[ip], ahora)
            if not self._intentos[ip]:
                del self._intentos[ip]
        self._proxima_limpieza = ahora + self.ventana_segundos
