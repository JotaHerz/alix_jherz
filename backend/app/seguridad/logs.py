"""Los tokens de los enlaces firmados no llegan a los logs (plan §11).

El contenedor ya arranca con `--no-access-log`; este filtro cubre el caso en que el comando de arranque cambie,
porque un token filtrado sirve hasta 30 días.
"""
import logging
import re

_RUTA_CON_TOKEN = re.compile(r"(/publico/(?:envios/detener|agendar|derechos/confirmar|derechos/eliminar|contenido/confirmar)/)[^\s?\"]+(?:\?[^\s\"]*)?")
MASCARA = r"\1***"


def enmascarar(texto: str) -> str:
    return _RUTA_CON_TOKEN.sub(MASCARA, texto)


class FiltroTokens(logging.Filter):
    """No descarta el registro: la ruta sigue sirviendo para diagnosticar, sin el token."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(enmascarar(a) if isinstance(a, str) else a for a in record.args)
        if isinstance(record.msg, str):
            record.msg = enmascarar(record.msg)
        return True


def instalar_filtro() -> None:
    """Idempotente: `crear_app` puede correr varias veces en un mismo proceso."""
    registro = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, FiltroTokens) for f in registro.filters):
        registro.addFilter(FiltroTokens())
