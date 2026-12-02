"""Acceso a datos del diagnóstico público (spec 001). Sin organizacion_id: los prospectos aún no
son organizaciones de ALIX (lo serán al convertirlos, T13).

Ley 1581: los datos personales viven solo en `prospectos`; nada de correo, nombre ni teléfono en
`trabajos.payload`, `eventos_embudo` ni en mensajes de log o de excepción.
"""
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.config import config

TRABAJOS_AL_REGISTRAR = ("enviar_informe", "notificar_admin")
CAMPOS_REGISTRO = ("correo", "nombre", "organizacion", "cargo", "ciudad", "telefono")


class _Duplicado(Exception):
    """La clave de idempotencia ya existía (carrera entre dos envíos)."""


class RepositorioPublico:
    def __init__(self, url: str | None = None):
        self.url = url or config.database_url

    @contextmanager
    def _con(self):
        with psycopg.connect(self.url, row_factory=dict_row) as con:
            yield con

    def registrar_diagnostico(self, clave: str, respuestas: dict, resultado: dict, lead_score: int,
                              registro: dict, autorizaciones: list[dict],
                              trabajos: tuple[str, ...] = TRABAJOS_AL_REGISTRAR) -> dict:
        """En UNA transacción: prospecto (por correo), evidencia de autorización (REQ-3.4),
        diagnóstico con su versión (REQ-5.6) y trabajos del outbox.
        Idempotente por `clave`: si ya existe devuelve ese diagnóstico con `nuevo=False`."""
        if existente := self.por_clave(clave):
            return {"id": existente["id"], "nuevo": False}
        try:
            with self._con() as con, con.transaction():
                prospecto_id = self._guardar_prospecto(con, registro)
                for a in autorizaciones:
                    con.execute("INSERT INTO autorizaciones (prospecto_id, finalidad, version_politica, "
                                "texto_mostrado, aceptada) VALUES (%s, %s, %s, %s, %s)",
                                (prospecto_id, a["finalidad"], a["version_politica"], a["texto_mostrado"],
                                 a["aceptada"]))
                fila = con.execute(
                    "INSERT INTO diagnosticos (prospecto_id, clave_idempotencia, respuestas, resultado, indice, "
                    "nivel, sector, lead_score, versiones) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (clave_idempotencia) DO NOTHING RETURNING id",
                    (prospecto_id, clave, Jsonb(respuestas), Jsonb(resultado), resultado["indice"],
                     resultado["nivel"], respuestas["ctx_sector"], lead_score, Jsonb(resultado["versiones"]))
                ).fetchone()
                if fila is None:
                    raise _Duplicado          # deshace prospecto y autorizaciones de este intento
                for tipo in trabajos:
                    con.execute("INSERT INTO trabajos (tipo, payload) VALUES (%s, %s)",
                                (tipo, Jsonb({"diagnostico_id": str(fila["id"])})))
                return {"id": fila["id"], "nuevo": True}
        except _Duplicado:
            return {"id": self.por_clave(clave)["id"], "nuevo": False}

    @staticmethod
    def _guardar_prospecto(con, registro: dict) -> str:
        datos = {k: registro.get(k) for k in CAMPOS_REGISTRO}
        return con.execute(
            "INSERT INTO prospectos (correo, nombre, organizacion, cargo, ciudad, telefono) "
            "VALUES (%(correo)s, %(nombre)s, %(organizacion)s, %(cargo)s, %(ciudad)s, %(telefono)s) "
            "ON CONFLICT (correo) DO UPDATE SET nombre = EXCLUDED.nombre, organizacion = EXCLUDED.organizacion, "
            "cargo = EXCLUDED.cargo, ciudad = EXCLUDED.ciudad, telefono = EXCLUDED.telefono, "
            "actualizado = now(), suprimido = NULL RETURNING id", datos).fetchone()["id"]

    def por_clave(self, clave: str) -> dict | None:
        with self._con() as con:
            return con.execute("SELECT * FROM diagnosticos WHERE clave_idempotencia = %s", (clave,)).fetchone()

    def diagnostico(self, diagnostico_id: str) -> dict | None:
        with self._con() as con:
            return con.execute("SELECT * FROM diagnosticos WHERE id = %s", (diagnostico_id,)).fetchone()

    def autorizaciones(self, prospecto_id: str) -> list[dict]:
        with self._con() as con:
            return con.execute("SELECT * FROM autorizaciones WHERE prospecto_id = %s ORDER BY finalidad",
                               (prospecto_id,)).fetchall()

    def trabajos_de(self, diagnostico_id: str) -> list[dict]:
        with self._con() as con:
            return con.execute("SELECT * FROM trabajos WHERE payload->>'diagnostico_id' = %s ORDER BY id",
                               (str(diagnostico_id),)).fetchall()
