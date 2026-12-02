"""Consultas de `/admin` (T13): leads con filtros, detalle y conversión a organización de ALIX.

La conversión (REQ-10.1, 10.2) ocurre en UNA transacción: crea la organización sin plan, copia las
respuestas del diagnóstico a `respuestas_encuesta`, guarda las rutas de criticidad, deja un registro
`encuesta_completa` con la fuente (diagnóstico y quién convirtió) y marca el diagnóstico.
"""
import json

from app.db.repositorio import insertar_respuestas, insertar_rutas
from app.db.repositorio_publico import SUPRIMIDO, RepositorioPublico
from app.rutas.criticidad import desde_respuestas

# Trabajos que ya no deben salir cuando el titular se suprime
TRABAJOS_AL_TITULAR = ("enviar_informe", "recordatorio")

# Estados del filtro de REQ-7.3 → condición SQL (texto fijo, nunca del usuario). Se cruzan: informe
# y agenda son ejes distintos, así que un diagnóstico agendado con el informe pendiente sale en ambos.
ESTADOS = {
    "registrado": "d.estado_informe = 'pendiente'",
    "informe_entregado": "d.estado_informe = 'entregado'",
    "informe_no_entregado": "d.estado_informe = 'informe_no_entregado'",
    "sesion_agendada": "d.estado_agenda = 'agendada'",
}
COLUMNAS_LISTA = ("d.id, d.creado, d.sector, d.indice, d.nivel, d.lead_score, d.estado_informe, d.estado_agenda, "
                  f"d.organizacion_id, p.nombre, p.organizacion, p.cargo, p.ciudad, {SUPRIMIDO}")
RESPONDIDO_POR = "diagnostico_publico"


class DiagnosticoInexistente(Exception):
    pass


class YaConvertido(Exception):
    def __init__(self, organizacion_id: str):
        super().__init__(organizacion_id)
        self.organizacion_id = organizacion_id


class SinNombre(Exception):
    """El titular fue suprimido y no se indicó el nombre de la organización."""


class SolicitudInexistente(Exception):
    pass


class SolicitudYaResuelta(Exception):
    def __init__(self, estado: str):
        super().__init__(estado)
        self.estado = estado


def suprimir_titular(con, correo: str, conservar_respuestas: bool, preguntas_texto: list[str]) -> int:
    """REQ-8.2 dentro de una transacción abierta. Borra el prospecto y sus autorizaciones; sus
    diagnósticos quedan con `prospecto_id = NULL` y sin respuestas de texto libre (o se borran si la
    política no conserva respuestas). Cancela informes y recordatorios pendientes. Devuelve cuántos
    diagnósticos tenía. `solicitudes_titular` conserva el correo como evidencia de la atención."""
    p = con.execute("SELECT id FROM prospectos WHERE correo = %s FOR UPDATE", (correo,)).fetchone()
    if p is None:
        return 0
    ids = [str(f["id"]) for f in con.execute("SELECT id FROM diagnosticos WHERE prospecto_id = %s",
                                             (p["id"],)).fetchall()]
    if conservar_respuestas:
        con.execute("UPDATE trabajos SET estado = 'hecho', ultimo_error = 'titular_suprimido' "
                    "WHERE estado = 'pendiente' AND tipo = ANY(%s) AND payload->>'diagnostico_id' = ANY(%s)",
                    (list(TRABAJOS_AL_TITULAR), ids))
        con.execute("UPDATE diagnosticos SET prospecto_id = NULL, respuestas = respuestas - %s::text[] "
                    "WHERE prospecto_id = %s", (preguntas_texto, p["id"]))
    else:
        con.execute("DELETE FROM trabajos WHERE payload->>'diagnostico_id' = ANY(%s)", (ids,))
        con.execute("DELETE FROM citas WHERE diagnostico_id::text = ANY(%s)", (ids,))
        con.execute("DELETE FROM diagnosticos WHERE prospecto_id = %s", (p["id"],))
    con.execute("DELETE FROM autorizaciones WHERE prospecto_id = %s", (p["id"],))
    con.execute("DELETE FROM prospectos WHERE id = %s", (p["id"],))
    return len(ids)


def _filtros(sector: str | None, nivel: int | None, score_min: int | None, estado: str | None):
    condiciones, params = [], []
    if sector:
        condiciones.append("d.sector = %s")
        params.append(sector)
    if nivel is not None:
        condiciones.append("d.nivel = %s")
        params.append(nivel)
    if score_min is not None:
        condiciones.append("d.lead_score >= %s")
        params.append(score_min)
    if estado:
        condiciones.append(ESTADOS[estado])
    return (" WHERE " + " AND ".join(condiciones)) if condiciones else "", params


class RepositorioAdmin(RepositorioPublico):
    def listar_diagnosticos(self, sector: str | None = None, nivel: int | None = None,
                            score_min: int | None = None, estado: str | None = None,
                            pagina: int = 1, por_pagina: int = 25) -> dict:
        donde, params = _filtros(sector, nivel, score_min, estado)
        desde = "FROM diagnosticos d LEFT JOIN prospectos p ON p.id = d.prospecto_id" + donde
        with self._con() as con:
            total = con.execute(f"SELECT count(*) AS n {desde}", params).fetchone()["n"]
            filas = con.execute(f"SELECT {COLUMNAS_LISTA} {desde} ORDER BY d.creado DESC, d.id LIMIT %s OFFSET %s",
                                [*params, por_pagina, (pagina - 1) * por_pagina]).fetchall()
        return {"total": total, "pagina": pagina, "por_pagina": por_pagina, "diagnosticos": filas}

    def convertir(self, diagnostico_id: str, convertido_por: str, nombre: str | None = None) -> str:
        """Devuelve el id de la organización creada. Lanza DiagnosticoInexistente, YaConvertido o SinNombre."""
        with self._con() as con, con.transaction():
            d = con.execute(
                "SELECT d.id, d.respuestas, d.sector, d.organizacion_id, p.organizacion "
                "FROM diagnosticos d LEFT JOIN prospectos p ON p.id = d.prospecto_id "
                "WHERE d.id = %s FOR UPDATE OF d", (diagnostico_id,)).fetchone()
            if d is None:
                raise DiagnosticoInexistente(diagnostico_id)
            if d["organizacion_id"]:
                raise YaConvertido(str(d["organizacion_id"]))
            nombre = (nombre or "").strip() or d["organizacion"]
            if not nombre:
                raise SinNombre(diagnostico_id)
            respuestas = {k: v for k, v in d["respuestas"].items() if v not in (None, "")}
            resultado = desde_respuestas(respuestas)
            org = str(con.execute("INSERT INTO organizaciones (nombre, sector) VALUES (%s, %s) RETURNING id",
                                  (nombre, d["sector"])).fetchone()["id"])
            insertar_respuestas(con, org, respuestas, RESPONDIDO_POR)
            insertar_rutas(con, org, resultado["rutas"])
            con.execute(
                "INSERT INTO registros (organizacion_id, fase, tipo, titulo, contenido, fuente) "
                "VALUES (%s, 2, 'encuesta_completa', %s, %s, %s)",
                (org, "Encuesta de madurez completa (desde el diagnóstico público)",
                 json.dumps({"indice_global": resultado["puntuacion"]["indice_global"],
                             "diagnostico_id": str(diagnostico_id), "convertido_por": convertido_por},
                            ensure_ascii=False),
                 f"{RESPONDIDO_POR}:{diagnostico_id}"))
            con.execute("UPDATE diagnosticos SET organizacion_id = %s, convertido_por = %s WHERE id = %s",
                        (org, convertido_por, diagnostico_id))
            return org

    # --- Derechos del titular (T14) ------------------------------------------------------
    def solicitudes_titular(self, estado: str | None = None) -> list[dict]:
        donde, params = (" WHERE estado = %s", [estado]) if estado else ("", [])
        with self._con() as con:
            return con.execute(f"SELECT * FROM solicitudes_titular{donde} ORDER BY creado DESC LIMIT 200",
                               params).fetchall()

    def resolver_solicitud(self, solicitud_id: str, decision: str, resuelto_por: str,
                           conservar_respuestas: bool, preguntas_texto: list[str]) -> dict:
        """`decision`: resuelta | rechazada. Una supresión resuelta borra los datos del titular en la
        misma transacción. Lanza SolicitudInexistente o SolicitudYaResuelta."""
        with self._con() as con, con.transaction():
            s = con.execute("SELECT * FROM solicitudes_titular WHERE id = %s FOR UPDATE", (solicitud_id,)).fetchone()
            if s is None:
                raise SolicitudInexistente(solicitud_id)
            if s["estado"] != "pendiente":
                raise SolicitudYaResuelta(s["estado"])
            diagnosticos = 0
            if s["tipo"] == "supresion" and decision == "resuelta":
                diagnosticos = suprimir_titular(con, s["correo"], conservar_respuestas, preguntas_texto)
            con.execute("UPDATE solicitudes_titular SET estado = %s, resuelto = now(), resuelto_por = %s "
                        "WHERE id = %s", (decision, resuelto_por, solicitud_id))
            return {"id": str(solicitud_id), "tipo": s["tipo"], "estado": decision,
                    "diagnosticos_anonimizados": diagnosticos}
