"""Hilo que atiende la cola dentro del mismo contenedor (ADR-004, plan §8). Un solo proceso, cada 20 segundos."""
import logging
import threading
from collections.abc import Callable
from datetime import date, datetime, timezone

from app.config import config
from app.db.repositorio_publico import RepositorioPublico
from app.notificaciones.correo import ProveedorResend
from app.notificaciones.outbox import COLOMBIA, procesar_siguiente

INTERVALO_SEGUNDOS = 20.0
TIEMPO_PARA_DETENER_SEGUNDOS = 30.0
NOMBRE_HILO = "alix-worker"
LARGO_MINIMO_SECRETO = 32

logger = logging.getLogger(__name__)


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


class TareaDiaria:
    """Corre una vez por día en Colombia. Solo cuenta como hecha si terminó bien: si falla, se reintenta en el siguiente ciclo.

    Un reinicio la repite el mismo día, y por eso la tarea debe ser idempotente.
    """

    def __init__(self, tarea: Callable[[datetime], object], reloj: Callable[[], datetime] = _ahora):
        self._tarea = tarea
        self._reloj = reloj
        self._ultimo_dia: date | None = None

    def correr_si_toca(self) -> None:
        ahora = self._reloj()
        dia = ahora.astimezone(COLOMBIA).date()
        if dia != self._ultimo_dia:
            self._tarea(ahora)
            self._ultimo_dia = dia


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


def tarea_diaria(repo: RepositorioPublico) -> Callable[[datetime], None]:
    """Ambas son idempotentes, como exige `TareaDiaria`."""
    def tarea(ahora: datetime) -> None:
        repo.encolar_recordatorios(ahora)
        repo.purgar_solicitudes_sin_confirmar(ahora)
    return tarea


def crear_worker() -> Worker:
    """Falla al arrancar si falta configuración: es peor descubrirlo con los informes ya marcados como no entregados."""
    requeridos = {"RESEND_API_KEY": config.resend_api_key, "ADMIN_CORREO": config.admin_correo,
                  "ENLACES_SECRETO": config.enlaces_secreto}
    faltantes = [nombre for nombre, valor in requeridos.items() if not valor]
    if faltantes:
        raise RuntimeError(f"ALIX_WORKER_ACTIVO exige: {', '.join(faltantes)}")
    if len(config.enlaces_secreto) < LARGO_MINIMO_SECRETO:     # con un secreto débil, un enlace propio permite adivinarlo sin conexión
        raise RuntimeError(f"ENLACES_SECRETO debe tener al menos {LARGO_MINIMO_SECRETO} caracteres.")
    repo = RepositorioPublico()
    proveedor = ProveedorResend(config.resend_api_key)
    diaria = TareaDiaria(tarea_diaria(repo))

    def ciclo() -> bool:
        diaria.correr_si_toca()
        return procesar_siguiente(repo, proveedor)

    return Worker(ciclo)
