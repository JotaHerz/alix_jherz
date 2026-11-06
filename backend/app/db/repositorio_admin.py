"""Acceso a datos de /admin (spec REQ-7.3, 10.1, 10.2). Solo se llama detrás de la sesión del administrador.

Como el repositorio público, no filtra por organización: un prospecto aún no es cliente (ADR-003). Convertir es el paso
que crea su organización, y lo que se copia a ella queda bajo su `organizacion_id`.
"""
import hashlib
import hmac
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


class SolicitudYaResuelta(Exception):
    pass


class SolicitudSinConfirmar(Exception):
    """Sin el botón del correo no hay verificación del titular (REQ-8.1): nunca se atiende, y menos se borra."""


class SecretoFaltante(Exception):
    """Sin CORREO_HASH_SECRETO no se puede conservar el hash: mejor no borrar nada (plan §8)."""


def hash_correo(correo: str) -> str:
    """HMAC y no un hash simple, porque un hash de un correo se puede adivinar probando correos."""
    if not config.correo_hash_secreto:
        raise SecretoFaltante
    return hmac.new(config.correo_hash_secreto.encode(), correo.strip().lower().encode(), hashlib.sha256).hexdigest()


def _citas_vigentes(con: psycopg.Connection, correo: str) -> list[dict]:
    """Sin fecha cuenta como vigente: el webhook la traía ilegible y no se sabe si ya pasó."""
    return con.execute(
        "SELECT c.proveedor_ref, c.inicio FROM citas c JOIN diagnosticos d ON d.id = c.diagnostico_id "
        "JOIN prospectos p ON p.id = d.prospecto_id WHERE p.correo = %s AND c.estado = 'confirmada' "
        "AND (c.inicio IS NULL OR c.inicio > now()) ORDER BY c.inicio", (correo,)).fetchall()


def _organizaciones_con_plan(con: psycopg.Connection, correo: str) -> list[str]:
    filas = con.execute("SELECT o.id FROM organizaciones o JOIN diagnosticos d ON d.organizacion_id = o.id "
                        "JOIN prospectos p ON p.id = d.prospecto_id WHERE p.correo = %s AND o.plan IS NOT NULL", (correo,)).fetchall()
    return [str(f["id"]) for f in filas]


def _cortar_vinculos_con_proveedores(con: psycopg.Connection, prospecto_id, correo: str) -> list[dict]:
    """Con el uid de Cal.com o el id de Resend, el diagnóstico sin titular se podría volver a unir a una persona.

    Devuelve las citas futuras: siguen en Cal.com, y alguien debe cancelarlas allí.
    """
    condicion = "SELECT id FROM diagnosticos WHERE prospecto_id = %s"
    con.execute(f"{condicion} FOR UPDATE", (prospecto_id,))       # un webhook simultáneo no debe dejar una cita sin titular
    por_cancelar = _citas_vigentes(con, correo)
    con.execute(f"DELETE FROM citas WHERE diagnostico_id IN ({condicion})", (prospecto_id,))
    con.execute(f"UPDATE trabajos SET proveedor_ref = NULL WHERE payload->>'diagnostico_id' IN (SELECT id::text FROM ({condicion}) d)",
                (prospecto_id,))
    con.execute("UPDATE trabajos SET proveedor_ref = NULL WHERE payload->>'solicitud_id' IN "
                "(SELECT id::text FROM solicitudes_titular WHERE correo = %s)", (correo,))
    return por_cancelar


def _borrar_titular(con: psycopg.Connection, correo: str) -> dict:
    """Borra todo lo del titular en la transacción de quien llama (plan §8). [VALIDAR LEGAL D8]

    Decisión provisional sobre lo ya convertido: sin plan elegido, la organización no pasó de la conversión y se borra
    con lo copiado; con plan hay una relación comercial y se conserva, avisando al administrador para que la revise.
    Los diagnósticos quedan sin titular: sus respuestas son cerradas y `ctx_dolor` no entra por el flujo público.
    """
    prospecto = con.execute("SELECT id FROM prospectos WHERE correo = %s FOR UPDATE", (correo,)).fetchone()
    if prospecto is None:
        return {"organizaciones_eliminadas": [], "organizaciones_conservadas": [], "citas_por_cancelar": []}
    citas_por_cancelar = _cortar_vinculos_con_proveedores(con, prospecto["id"], correo)
    con.execute("DELETE FROM registros_diagnostico WHERE diagnostico_id IN (SELECT id FROM diagnosticos WHERE prospecto_id = %s)",
                (prospecto["id"],))
    organizaciones = con.execute(
        "SELECT o.id, o.plan FROM organizaciones o JOIN diagnosticos d ON d.organizacion_id = o.id WHERE d.prospecto_id = %s",
        (prospecto["id"],)).fetchall()
    eliminadas = [str(o["id"]) for o in organizaciones if o["plan"] is None]
    if eliminadas:
        con.execute("UPDATE diagnosticos SET convertido_por = NULL WHERE organizacion_id = ANY(%s::uuid[])", (eliminadas,))
        con.execute("DELETE FROM organizaciones WHERE id = ANY(%s::uuid[])", (eliminadas,))
    con.execute("UPDATE diagnosticos SET hash_cuerpo = NULL WHERE prospecto_id = %s", (prospecto["id"],))
    con.execute("DELETE FROM prospectos WHERE id = %s", (prospecto["id"],))
    return {"organizaciones_eliminadas": eliminadas,
            "organizaciones_conservadas": [str(o["id"]) for o in organizaciones if o["plan"] is not None],
            "citas_por_cancelar": citas_por_cancelar}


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

    def solicitudes(self) -> list[dict]:
        """Solo las confirmadas: lo demás no ha pasado la verificación del titular (REQ-8.1). Primero las pendientes."""
        with self._conexion() as con:
            filas = con.execute("SELECT id, correo, tipo, detalle, estado, creado, confirmada, resuelto, resuelto_por "
                                "FROM solicitudes_titular WHERE confirmada IS NOT NULL "
                                "ORDER BY estado = 'pendiente' DESC, creado DESC LIMIT 200").fetchall()
            return [self._con_lo_que_quedara_por_revisar(con, f) for f in filas]

    def _con_lo_que_quedara_por_revisar(self, con: psycopg.Connection, fila: dict) -> dict:
        """Se muestra antes de aprobar: después se borra, y un doble clic o una recarga perderían el aviso de la respuesta."""
        pendiente = fila["tipo"] == "supresion" and fila["estado"] == "pendiente" and fila["correo"]
        return {**fila, "citas_por_cancelar": _citas_vigentes(con, fila["correo"]) if pendiente else [],
                "organizaciones_con_plan": _organizaciones_con_plan(con, fila["correo"]) if pendiente else []}

    def resolver(self, solicitud_id: str, resuelto_por: str) -> dict:
        """Todo o nada. Una supresión cierra además las demás solicitudes del titular, que también llevan su correo."""
        with self._conexion() as con:
            s = con.execute("SELECT correo, tipo, estado, confirmada FROM solicitudes_titular WHERE id = %s FOR UPDATE",
                            (solicitud_id,)).fetchone()
            if s is None:
                raise LookupError(solicitud_id)
            if s["estado"] != "pendiente":
                raise SolicitudYaResuelta
            if s["confirmada"] is None:
                raise SolicitudSinConfirmar
            if s["tipo"] != "supresion":
                con.execute("UPDATE solicitudes_titular SET estado = 'atendida', resuelto = now(), resuelto_por = %s WHERE id = %s",
                            (resuelto_por, solicitud_id))
                return {"estado": "atendida", "organizaciones_eliminadas": [], "organizaciones_conservadas": [], "citas_por_cancelar": []}
            huella = hash_correo(s["correo"])        # antes de borrar: sin secreto no se toca nada
            resultado = _borrar_titular(con, s["correo"])
            con.execute("UPDATE solicitudes_titular SET correo = NULL, detalle = NULL, correo_hash = %s, estado = 'atendida', "
                        "resuelto = now(), resuelto_por = %s WHERE correo = %s", (huella, resuelto_por, s["correo"]))
            return {"estado": "atendida", **resultado}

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
                if valor is None or valor == "":     # opcional sin responder: guardarla corrompería la lectura de la consola
                    continue
                # El origen es el diagnóstico, no el nombre de quien respondió: así no se copia un dato personal.
                con.execute("INSERT INTO respuestas_encuesta (organizacion_id, pregunta_id, valor, respondido_por) "
                            "VALUES (%s, %s, %s, %s)",
                            (organizacion_id, pregunta_id, serializar_respuesta(valor), f"diagnostico:{diagnostico_id}"))
            con.execute("UPDATE diagnosticos SET organizacion_id = %s, convertido_por = %s WHERE id = %s",
                        (organizacion_id, convertido_por, diagnostico_id))
        return str(organizacion_id)
