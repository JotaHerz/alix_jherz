"""Servidor para el E2E de T19: API y cola reales sobre Postgres, con correo, PDF y Turnstile falsos. Nunca se usa en producción.

Lo arranca `frontend/landing/playwright.flujo.config.ts`. Usa una base propia que recrea en cada corrida y la borra al salir;
si Playwright lo mata antes, queda hasta la siguiente corrida.
"""
import os
import threading
from pathlib import Path

import psycopg
import uvicorn
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

BASE = "alix_e2e_flujo"
PUERTO = int(os.environ.get("ALIX_E2E_PUERTO_API", "8010"))
LANDING = os.environ.get("ALIX_E2E_LANDING", "http://localhost:4323")
SERVIDOR = os.environ.get("DATABASE_URL", "postgresql://alix:alix@localhost:5433/alix")


def _recrear_base() -> str:
    if conninfo_to_dict(SERVIDOR).get("dbname") == BASE:
        raise RuntimeError("DATABASE_URL debe apuntar a otra base del mismo servidor.")
    with psycopg.connect(SERVIDOR, autocommit=True) as con:
        con.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(BASE)))
        con.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(BASE)))
    return make_conninfo(SERVIDOR, dbname=BASE)


def _borrar_base() -> None:
    with psycopg.connect(SERVIDOR, autocommit=True) as con:
        con.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(BASE)))


URL_BASE = _recrear_base()
# La configuración se lee al importar `app`: todo esto debe estar antes.
os.environ.update({
    "DATABASE_URL": URL_BASE, "ALIX_CORS_ORIGENES": LANDING, "ALIX_URL_PUBLICA": f"http://localhost:{PUERTO}", "ALIX_URL_LANDING": LANDING,
    "ALIX_URL_AGENDA": f"{LANDING}/politica-datos", "ENLACES_SECRETO": "e" * 40, "ADMIN_CORREO": "admin@ejemplo.test",
    "ALIX_WORKER_ACTIVO": "false", "ALIX_LIMITE_IP_MAX": "1000", "ALIX_LIMITE_EVENTOS_MAX": "1000",
})

from app.api import publico  # noqa: E402
from app.db.migrar import migrar  # noqa: E402
from app.db.repositorio_publico import RepositorioPublico  # noqa: E402
from app.main import crear_app  # noqa: E402
from app.notificaciones.outbox import procesar_siguiente  # noqa: E402


class CorreoFalso:
    def __init__(self):
        self.enviados: list[dict] = []
        self._candado = threading.Lock()

    def enviar(self, mensaje, clave: str) -> str:
        with self._candado:
            self.enviados.append({"para": mensaje.para, "asunto": mensaje.asunto, "html": mensaje.html, "clave": clave,
                                  "tipo": mensaje.etiquetas.get("tipo"), "adjuntos": [a.nombre for a in mensaje.adjuntos]})
            return f"falso-{len(self.enviados)}"

    def todos(self) -> list[dict]:
        with self._candado:
            return list(self.enviados)


def _pdf_falso(*_a, **_k) -> bytes:
    return b"%PDF-falso"     # el PDF real se prueba en Docker: WeasyPrint necesita librerias del sistema


def _cola(repo: RepositorioPublico, correo: CorreoFalso, parar: threading.Event) -> None:
    while not parar.is_set():
        while procesar_siguiente(repo, correo, generar_pdf=_pdf_falso):
            pass
        parar.wait(0.2)


def main() -> None:
    migrar(URL_BASE)
    correo = CorreoFalso()
    aplicacion = crear_app()
    aplicacion.dependency_overrides[publico.obtener_verificador] = lambda: (lambda _token: True)
    aplicacion.add_api_route("/__correos", correo.todos, methods=["GET"])
    parar = threading.Event()
    threading.Thread(target=_cola, args=(RepositorioPublico(), correo, parar), daemon=True).start()
    try:
        uvicorn.run(aplicacion, host="127.0.0.1", port=PUERTO, log_level="warning")
    finally:
        parar.set()
        _borrar_base()


if __name__ == "__main__":
    os.chdir(Path(__file__).parents[1])
    main()
