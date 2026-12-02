"""Consultas de `/admin` (T13): leads con filtros, detalle y conversión a organización de ALIX.

La conversión (REQ-10.1, 10.2) ocurre en UNA transacción: crea la organización sin plan, copia las
respuestas del diagnóstico a `respuestas_encuesta`, guarda las rutas de criticidad, deja un registro
`encuesta_completa` con la fuente (diagnóstico y quién convirtió) y marca el diagnóstico.
"""
import json

from app.db.repositorio import insertar_respuestas, insertar_rutas
from app.db.repositorio_publico import RepositorioPublico
from app.rutas.criticidad import desde_respuestas

# Estados del filtro de REQ-7.3 → condición SQL (texto fijo, nunca del usuario). Se cruzan: informe
# y agenda son ejes distintos, así que un diagnóstico agendado con el informe pendiente sale en ambos.
ESTADOS = {
    "registrado": "d.estado_informe = 'pendiente'",
    "informe_entregado": "d.estado_informe = 'entregado'",
    "informe_no_entregado": "d.estado_informe = 'informe_no_entregado'",
    "sesion_agendada": "d.estado_agenda = 'agendada'",
}
COLUMNAS_LISTA = ("d.id, d.creado, d.sector, d.indice, d.nivel, d.lead_score, d.estado_informe, d.estado_agenda, "
                  "d.organizacion_id, p.nombre, p.organizacion, p.cargo, p.ciudad, p.suprimido")
RESPONDIDO_POR = "diagnostico_publico"


class DiagnosticoInexistente(Exception):
    pass


class YaConvertido(Exception):
    def __init__(self, organizacion_id: str):
        super().__init__(organizacion_id)
        self.organizacion_id = organizacion_id


class SinNombre(Exception):
    """El titular fue suprimido y no se indicó el nombre de la organización."""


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
