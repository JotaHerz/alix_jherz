"""API de ALIX: arma la aplicación con sus routers.

- `/publico`: diagnóstico de la landing, sin autenticación (spec 001).
- `/admin`: administración de JHERZ, con sesión (T13); cabeceras sin caché ni marcos.
- consola (`/organizaciones/...`): solo con ALIX_HABILITAR_CONSOLA=true; apagada en producción (C8).
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import metodologia
from app.api import admin, consola, publico
from app.config import config


@asynccontextmanager
async def _ciclo_de_vida(app: FastAPI):
    """Con ALIX_WORKER_ACTIVO=true arranca el hilo del outbox (informes y avisos, T10)."""
    detener = None
    if config.alix_worker_activo:
        from app.notificaciones import worker
        detener = worker.iniciar()
    yield
    if detener:
        detener.set()


def crear_app(habilitar_consola: bool | None = None) -> FastAPI:
    habilitar = config.alix_habilitar_consola if habilitar_consola is None else habilitar_consola
    app = FastAPI(title="ALIX · JHERZ.TECH", version="0.1.0", lifespan=_ciclo_de_vida)

    @app.get("/salud")
    def salud():
        return {"ok": True, "fases": [f["nombre"] for f in metodologia.fases()]}

    @app.middleware("http")
    async def _cabeceras_admin(request, siguiente):
        """`/admin` muestra datos personales: sin caché, sin marcos y sin Referer (REQ-7.4)."""
        respuesta = await siguiente(request)
        if request.url.path.startswith("/admin"):
            respuesta.headers.update({"Cache-Control": "no-store", "X-Frame-Options": "DENY",
                                      "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"})
        return respuesta

    app.include_router(publico.router)
    app.include_router(admin.router)
    if habilitar:
        app.include_router(consola.router)
    return app


app = crear_app()
