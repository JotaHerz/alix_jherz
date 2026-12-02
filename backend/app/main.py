"""API de ALIX: arma la aplicación con sus routers.

- `/publico`: diagnóstico de la landing, sin autenticación (spec 001).
- `/admin`: administración de JHERZ, con sesión (T13).
- consola (`/organizaciones/...`): solo con ALIX_HABILITAR_CONSOLA=true; apagada en producción (C8).
"""
from fastapi import FastAPI

from app import metodologia
from app.api import admin, consola, publico
from app.config import config


def crear_app(habilitar_consola: bool | None = None) -> FastAPI:
    habilitar = config.alix_habilitar_consola if habilitar_consola is None else habilitar_consola
    app = FastAPI(title="ALIX · JHERZ.TECH", version="0.1.0")

    @app.get("/salud")
    def salud():
        return {"ok": True, "fases": [f["nombre"] for f in metodologia.fases()]}

    app.include_router(publico.router)
    app.include_router(admin.router)
    if habilitar:
        app.include_router(consola.router)
    return app


app = crear_app()
