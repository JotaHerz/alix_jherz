"""Acceso a datos de /admin (spec REQ-7.3, 10.1, 10.2). Solo se llama detrás de la sesión del administrador.

Como el repositorio público, no filtra por organización: un prospecto aún no es cliente (ADR-003). Convertir es el paso
que crea su organización, y lo que se copia a ella queda bajo su `organizacion_id`.
"""
from dataclasses import dataclass

import psycopg
from psycopg.rows import dict_row

from app.config import config
from app.encuesta.puntuacion import serializar_respuesta

ESTADOS = {
    "registrado": "Registrado",
    "informe_entregado": "Informe entregado",
    "informe_no_entregado": "Informe no entregado",
    "sesion_agendada": "Sesión agendada",
}

# Un solo estado por fila. La sesión agendada manda: es lo más avanzado del embudo, aunque el informe haya rebotado.
# T11 debe escribir 'agendada' en `estado_agenda`.
_ESTADO = ("CASE WHEN d.estado_agenda = 'agendada' THEN 'sesion_agendada' "
           "WHEN d.estado_informe = 'enviado' THEN 'informe_entregado' "
           "WHEN d.estado_informe = 'no_entregado' THEN 'informe_no_entregado' "
           "ELSE 'registrado' END")
_DESDE = ("FROM diagnosticos d LEFT JOIN prospectos p ON p.id = d.prospecto_id "
          "LEFT JOIN registros_diagnostico r ON r.diagnostico_id = d.id")
_CAMPOS_LISTA = ("d.id, d.creado, d.sector, d.indice, d.nivel, d.lead_score, d.organizacion_id, "
                 f"{_ESTADO} AS estado, r.nombre, r.organizacion, p.correo")


class DiagnosticoYaConvertido(Exception):
    def __init__(self, organizacion_id: str):
        super().__init__("El diagnóstico ya se convirtió.")
        self.organizacion_id = organizacion_id


class DiagnosticoSinDatos(Exception):
    """El snapshot ya no existe (supresión): no hay nombre con el cual crear la organización."""


@dataclass(frozen=True)
class Filtros:
    sector: str | None = None
    nivel: int | None = None
    score_min: int | None = None     # sobre el lead score actual
    estado: str | None = None


def _condiciones(filtros: Filtros) -> tuple[str, list]:
    """Fragmentos fijos con parámetros: ningún valor del usuario entra en el texto de la consulta."""
    candidatas = (("d.sector = %s", filtros.sector), ("d.nivel = %s", filtros.nivel),
                  ("d.lead_score >= %s", filtros.score_min), (f"{_ESTADO} = %s", filtros.estado))
    activas = [(sql, valor) for sql, valor in candidatas if valor is not None]
    if not activas:
        return "", []
    return " WHERE " + " AND ".join(sql for sql, _ in activas), [valor for _, valor in activas]


class RepositorioAdmin:
    def __init__(self, url: str | None = None):
        self.url = url or config.database_url

    def _conexion(self) -> psycopg.Connection:
        return psycopg.connect(self.url, row_factory=dict_row)

    def listar(self, filtros: Filtros, pagina: int, por_pagina: int) -> dict:
        condiciones, parametros = _condiciones(filtros)
        with self._conexion() as con:
            total = con.execute(f"SELECT count(*) AS n {_DESDE}{condiciones}", parametros).fetchone()["n"]
            filas = con.execute(f"SELECT {_CAMPOS_LISTA} {_DESDE}{condiciones} ORDER BY d.creado DESC, d.id LIMIT %s OFFSET %s",
                                [*parametros, por_pagina, (pagina - 1) * por_pagina]).fetchall()
        return {"total": total, "diagnosticos": filas}

    def detalle(self, diagnostico_id: str) -> dict | None:
        """Sin `hash_cuerpo` ni la clave de idempotencia, que no le sirven al administrador."""
        with self._conexion() as con:
            fila = con.execute(
                f"SELECT {_CAMPOS_LISTA}, d.prospecto_id, d.respuestas, d.resultado, d.lead_score_inicial, "
                "d.peso_correo_verificado, d.versiones, d.estado_informe, d.estado_agenda, d.convertido_por, "
                "r.cargo, r.ciudad, r.telefono, p.correo_verificado, p.contenido_confirmado, p.envios_detenidos "
                f"{_DESDE} WHERE d.id = %s", (diagnostico_id,)).fetchone()
            if fila is None:
                return None
            autorizaciones = con.execute(
                "SELECT finalidad, version_autorizacion, aceptada, fecha FROM autorizaciones WHERE prospecto_id = %s "
                "ORDER BY fecha, finalidad", (fila.pop("prospecto_id"),)).fetchall()
            citas = con.execute("SELECT proveedor_ref, inicio, estado FROM citas WHERE diagnostico_id = %s ORDER BY inicio",
                                (diagnostico_id,)).fetchall()
        return {**fila, "autorizaciones": autorizaciones, "citas": citas}

    def convertir(self, diagnostico_id: str, convertido_por: str) -> str:
        """Todo o nada. El bloqueo evita que dos conversiones simultáneas creen dos organizaciones."""
        with self._conexion() as con:
            d = con.execute("SELECT d.id, d.respuestas, d.sector, d.organizacion_id, r.organizacion AS nombre "
                            "FROM diagnosticos d LEFT JOIN registros_diagnostico r ON r.diagnostico_id = d.id "
                            "WHERE d.id = %s FOR UPDATE OF d", (diagnostico_id,)).fetchone()
            if d is None:
                raise LookupError(diagnostico_id)
            if d["organizacion_id"]:
                raise DiagnosticoYaConvertido(str(d["organizacion_id"]))
            if d["nombre"] is None:
                raise DiagnosticoSinDatos
            organizacion_id = con.execute("INSERT INTO organizaciones (nombre, sector) VALUES (%s, %s) RETURNING id",
                                          (d["nombre"], d["sector"])).fetchone()["id"]    # sin plan (CLAUDE.md, regla 7)
            for pregunta_id, valor in d["respuestas"].items():
                # El origen es el diagnóstico, no el nombre de quien respondió: así no se copia un dato personal.
                con.execute("INSERT INTO respuestas_encuesta (organizacion_id, pregunta_id, valor, respondido_por) "
                            "VALUES (%s, %s, %s, %s)",
                            (organizacion_id, pregunta_id, serializar_respuesta(valor), f"diagnostico:{diagnostico_id}"))
            con.execute("UPDATE diagnosticos SET organizacion_id = %s, convertido_por = %s WHERE id = %s",
                        (organizacion_id, convertido_por, diagnostico_id))
        return str(organizacion_id)
