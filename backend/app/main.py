"""Arma la API de ALIX. En producción solo responden /publico/* y /admin/* (ADR-003)."""
from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware
from starlette.types import Receive, Scope, Send

from app.api import admin, publico
from app.config import config


class CORSPublico(CORSMiddleware):
    """CORS solo en /publico/*: la administración no se llama desde otro origen, ni siquiera desde la landing."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith("/publico/"):
            await super().__call__(scope, receive, send)
        else:
            await self.app(scope, receive, send)


def crear_app(habilitar_consola: bool | None = None) -> FastAPI:
    """Sin argumento usa ALIX_HABILITAR_CONSOLA; si no está definida, queda apagada."""
    consola_activa = config.alix_habilitar_consola if habilitar_consola is None else habilitar_consola
    documentacion = {} if consola_activa else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    aplicacion = FastAPI(title="ALIX · JHERZ.TECH", version="0.1.0", **documentacion)
    aplicacion.add_middleware(CORSPublico, allow_origins=config.cors_origenes, allow_methods=["GET", "POST"],
                              allow_headers=["Content-Type", "Idempotency-Key"], expose_headers=["Retry-After"],
                              allow_credentials=False)
    aplicacion.include_router(publico.router)
    aplicacion.include_router(admin.router)
    if consola_activa:
        from app.api import consola      # apagada, ni siquiera se carga el agente
        aplicacion.include_router(consola.router)
    return aplicacion


app = crear_app()
