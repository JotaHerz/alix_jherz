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
TRABAJOS_DERECHOS = ("acuse_derechos", "aviso_derechos")
# Tras una supresión (T14) el diagnóstico queda sin prospecto: cuenta como suprimido.
SUPRIMIDO = "CASE WHEN d.prospecto_id IS NULL THEN d.creado ELSE p.suprimido END AS suprimido"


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

    def registrar_evento(self, tipo: str, sesion: str, seccion: str | None) -> None:
        """Embudo (REQ-9.1): solo tipo, sesión aleatoria y sección; nunca IP ni datos personales."""
        with self._con() as con:
            con.execute("INSERT INTO eventos_embudo (tipo, sesion, seccion) VALUES (%s, %s, %s)",
                        (tipo, sesion, seccion))

    def eventos(self, sesion: str) -> list[dict]:
        with self._con() as con:
            return con.execute("SELECT * FROM eventos_embudo WHERE sesion = %s ORDER BY id", (sesion,)).fetchall()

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

    # --- Outbox (T10) --------------------------------------------------------------------
    def datos_diagnostico(self, diagnostico_id) -> dict | None:
        """Diagnóstico + datos del prospecto, para armar el informe y el aviso al administrador."""
        if not diagnostico_id:
            return None
        with self._con() as con:
            return con.execute(
                f"SELECT d.*, p.correo, p.nombre, p.organizacion, p.cargo, p.ciudad, p.telefono, {SUPRIMIDO} "
                "FROM diagnosticos d LEFT JOIN prospectos p ON p.id = d.prospecto_id WHERE d.id = %s",
                (str(diagnostico_id),)).fetchone()

    @contextmanager
    def siguiente_trabajo(self):
        """El trabajo vencido más antiguo, bloqueado (SKIP LOCKED) hasta salir del bloque.
        Entrega None si no hay. Lo que se haga con el `Trabajo` se confirma junto al salir."""
        with self._con() as con, con.transaction():
            fila = con.execute(
                "SELECT * FROM trabajos WHERE estado = 'pendiente' AND proximo_intento <= now() "
                "ORDER BY proximo_intento, id FOR UPDATE SKIP LOCKED LIMIT 1").fetchone()
            yield Trabajo(con, fila) if fila else None

    # --- Agenda y recordatorio (T11) ------------------------------------------------------
    def registrar_agenda(self, diagnostico_id: str, proveedor_ref: str, inicio, estado_cita: str, estado_agenda: str) -> bool:
        """Guarda o actualiza la cita (por `proveedor_ref`) y el estado de agenda del diagnóstico.
        False si el diagnóstico no existe."""
        with self._con() as con, con.transaction():
            if not con.execute("SELECT 1 FROM diagnosticos WHERE id = %s", (diagnostico_id,)).fetchone():
                return False
            con.execute("INSERT INTO citas (diagnostico_id, proveedor_ref, inicio, estado) VALUES (%s, %s, %s, %s) "
                        "ON CONFLICT (proveedor_ref) DO UPDATE SET inicio = EXCLUDED.inicio, estado = EXCLUDED.estado",
                        (diagnostico_id, proveedor_ref, inicio, estado_cita))
            con.execute("UPDATE diagnosticos SET estado_agenda = %s WHERE id = %s", (estado_agenda, diagnostico_id))
            return True


    def encolar_recordatorios(self, ahora, dias: int, finalidad: str) -> int:
        """REQ-6.3: un recordatorio por diagnóstico sin agendar con más de `dias`, titular no suprimido y
        autorización de contacto comercial. El índice único de 002 impide duplicados."""
        with self._con() as con:
            return len(con.execute(
                "INSERT INTO trabajos (tipo, payload) "
                "SELECT 'recordatorio', jsonb_build_object('diagnostico_id', d.id::text) FROM diagnosticos d "
                "JOIN prospectos p ON p.id = d.prospecto_id "
                "WHERE d.estado_agenda = 'sin_agendar' AND d.creado <= %s - make_interval(days => %s) "
                "AND p.suprimido IS NULL "
                "AND EXISTS (SELECT 1 FROM autorizaciones a WHERE a.prospecto_id = p.id AND a.finalidad = %s "
                "            AND a.aceptada) "
                "ON CONFLICT ((payload->>'diagnostico_id')) WHERE tipo = 'recordatorio' DO NOTHING RETURNING id",
                (ahora, dias, finalidad)).fetchall())


    # --- Derechos del titular (T14, REQ-8.1) ---------------------------------------------
    def registrar_solicitud_titular(self, correo: str, tipo: str, detalle: str | None) -> str:
        """Solicitud + acuse al titular + aviso al administrador, en una transacción (payload: solo el id)."""
        with self._con() as con, con.transaction():
            solicitud_id = str(con.execute(
                "INSERT INTO solicitudes_titular (correo, tipo, detalle) VALUES (%s, %s, %s) RETURNING id",
                (correo, tipo, detalle or None)).fetchone()["id"])
            for trabajo in TRABAJOS_DERECHOS:
                con.execute("INSERT INTO trabajos (tipo, payload) VALUES (%s, %s)",
                            (trabajo, Jsonb({"solicitud_id": solicitud_id})))
            return solicitud_id

    def solicitud_titular(self, solicitud_id) -> dict | None:
        if not solicitud_id:
            return None
        with self._con() as con:
            return con.execute("SELECT * FROM solicitudes_titular WHERE id = %s", (str(solicitud_id),)).fetchone()

    def citas(self, diagnostico_id) -> list[dict]:
        with self._con() as con:
            return con.execute("SELECT * FROM citas WHERE diagnostico_id = %s ORDER BY creado", (str(diagnostico_id),)).fetchall()


class Trabajo:
    """Un trabajo del outbox tomado en una transacción abierta."""

    def __init__(self, con, fila: dict):
        self._con = con
        self.id, self.tipo, self.payload, self.intentos = fila["id"], fila["tipo"], fila["payload"], fila["intentos"]

    def hecho(self) -> None:
        self._con.execute("UPDATE trabajos SET estado = 'hecho', intentos = intentos + 1, ultimo_error = NULL "
                          "WHERE id = %s", (self.id,))

    def reintentar(self, error: str, espera_s: int) -> None:
        self._con.execute("UPDATE trabajos SET intentos = intentos + 1, ultimo_error = %s, "
                          "proximo_intento = now() + make_interval(secs => %s) WHERE id = %s",
                          (error, espera_s, self.id))

    def fallar(self, error: str) -> None:
        self._con.execute("UPDATE trabajos SET estado = 'fallido', intentos = intentos + 1, ultimo_error = %s "
                          "WHERE id = %s", (error, self.id))

    def marcar_informe(self, diagnostico_id, estado: str) -> None:
        self._con.execute("UPDATE diagnosticos SET estado_informe = %s WHERE id = %s", (estado, str(diagnostico_id)))

    def encolar(self, tipo: str, payload: dict) -> None:
        self._con.execute("INSERT INTO trabajos (tipo, payload) VALUES (%s, %s)", (tipo, Jsonb(payload)))
