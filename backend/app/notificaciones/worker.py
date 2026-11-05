"""Hilo que atiende la cola dentro del mismo contenedor (ADR-004, plan §8). Un solo proceso, cada 20 segundos."""
import logging
import threading
from collections.abc import Callable

from app.config import config
from app.db.repositorio_publico import RepositorioPublico
from app.notificaciones.correo import ProveedorResend
from app.notificaciones.outbox import procesar_siguiente

INTERVALO_SEGUNDOS = 20.0
TIEMPO_PARA_DETENER_SEGUNDOS = 30.0
NOMBRE_HILO = "alix-worker"

logger = logging.getLogger(__name__)


class Worker:
    def __init__(self, procesar: Callable[[], bool], intervalo: float = INTERVALO_SEGUNDOS):
        self._procesar = procesar
        self._intervalo = intervalo
        self._parar = threading.Event()
        self._hilo = threading.Thread(target=self._bucle, name=NOMBRE_HILO, daemon=True)

    def arrancar(self) -> None:
        self._hilo.start()

    def detener(self) -> None:
        self._parar.set()
        self._hilo.join(TIEMPO_PARA_DETENER_SEGUNDOS)

    def vivo(self) -> bool:
        return self._hilo.is_alive()

    def _bucle(self) -> None:
        while not self._parar.is_set():
            try:
                while not self._parar.is_set() and self._procesar():
                    pass
            except Exception as error:   # p. ej. la base caída: el hilo debe seguir vivo para el siguiente ciclo
                logger.error("El worker falló y reintentará: %s", type(error).__name__)
            self._parar.wait(self._intervalo)


def crear_worker() -> Worker:
    """Falla al arrancar si falta configuración: es peor descubrirlo con los informes ya marcados como no entregados."""
    requeridos = {"RESEND_API_KEY": config.resend_api_key, "ADMIN_CORREO": config.admin_correo,
                  "ENLACES_SECRETO": config.enlaces_secreto}
    faltantes = [nombre for nombre, valor in requeridos.items() if not valor]
    if faltantes:
        raise RuntimeError(f"ALIX_WORKER_ACTIVO exige: {', '.join(faltantes)}")
    repo = RepositorioPublico()
    proveedor = ProveedorResend(config.resend_api_key)
    return Worker(lambda: procesar_siguiente(repo, proveedor))
