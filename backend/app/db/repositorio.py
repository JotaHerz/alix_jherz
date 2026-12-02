"""Acceso a datos. Toda función recibe organizacion_id y filtra por él."""
import json
from contextlib import contextmanager

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from app import metodologia
from app.config import config

CONTEOS_POR_TABLA = {
    "iniciativa": "SELECT count(*) FROM iniciativas WHERE organizacion_id = %s",
    "kpi": "SELECT count(*) FROM kpis WHERE organizacion_id = %s",
    "medicion": "SELECT count(*) FROM mediciones WHERE organizacion_id = %s",
}


@contextmanager
def conexion():
    with psycopg.connect(config.database_url, row_factory=dict_row) as con:
        register_vector(con)
        yield con


class Repositorio:
    def __init__(self, organizacion_id: str):
        self.org = organizacion_id

    # --- Organización y estado -------------------------------------------------
    def organizacion(self) -> dict:
        with conexion() as c:
            return c.execute("SELECT * FROM organizaciones WHERE id = %s", (self.org,)).fetchone()

    def conteos_fase(self, fase: int) -> dict[str, int]:
        with conexion() as c:
            filas = c.execute(
                "SELECT tipo, count(*) AS n FROM registros WHERE organizacion_id = %s AND fase = %s GROUP BY tipo",
                (self.org, fase)).fetchall()
            conteos = {f["tipo"]: f["n"] for f in filas}
            for tipo, sql in CONTEOS_POR_TABLA.items():
                conteos[tipo] = c.execute(sql, (self.org,)).fetchone()["count"]
            return conteos

    def fase_aprobada(self, fase: int) -> bool:
        with conexion() as c:
            return c.execute("SELECT 1 FROM aprobaciones_fase WHERE organizacion_id = %s AND fase = %s",
                             (self.org, fase)).fetchone() is not None

    def aprobar_fase(self, fase: int, aprobado_por: str, comentario: str | None, siguiente: int | None):
        with conexion() as c:
            c.execute("INSERT INTO aprobaciones_fase (organizacion_id, fase, aprobado_por, comentario) "
                      "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                      (self.org, fase, aprobado_por, comentario))
            if siguiente:
                c.execute("UPDATE organizaciones SET fase_actual = %s WHERE id = %s", (siguiente, self.org))

    # --- Registros, requerimientos --------------------------------------------
    def registrar(self, fase: int, tipo: str, titulo: str, contenido: dict, fuente: str) -> str:
        with conexion() as c:
            return str(c.execute(
                "INSERT INTO registros (organizacion_id, fase, tipo, titulo, contenido, fuente) "
                "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (self.org, fase, tipo, titulo, json.dumps(contenido, ensure_ascii=False), fuente)).fetchone()["id"])

    def registros(self, tipo: str | None = None, fase: int | None = None) -> list[dict]:
        sql, args = "SELECT tipo, fase, titulo, contenido, fuente FROM registros WHERE organizacion_id = %s", [self.org]
        if tipo:
            sql, args = sql + " AND tipo = %s", args + [tipo]
        if fase:
            sql, args = sql + " AND fase = %s", args + [fase]
        with conexion() as c:
            return c.execute(sql + " ORDER BY creado", args).fetchall()

    def pedir_requerimiento(self, fase: int, pregunta: str, motivo: str, critico: bool) -> str:
        with conexion() as c:
            return str(c.execute(
                "INSERT INTO requerimientos (organizacion_id, fase, pregunta, motivo, critico) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (self.org, fase, pregunta, motivo, critico)).fetchone()["id"])

    def requerimientos_abiertos(self) -> list[dict]:
        with conexion() as c:
            return c.execute("SELECT id, fase, pregunta, critico FROM requerimientos "
                             "WHERE organizacion_id = %s AND estado = 'abierto'", (self.org,)).fetchall()

    # --- Encuesta ---------------------------------------------------------------
    def guardar_respuestas(self, respuestas: dict, respondido_por: str | None):
        with conexion() as c:
            insertar_respuestas(c, self.org, respuestas, respondido_por)

    def respuestas(self) -> dict:
        with conexion() as c:
            filas = c.execute("SELECT pregunta_id, valor FROM respuestas_encuesta WHERE organizacion_id = %s",
                              (self.org,)).fetchall()
            return {f["pregunta_id"]: texto_a_valor(f["pregunta_id"], f["valor"]) for f in filas}

    # --- Rutas de criticidad y plan documental ---------------------------------
    def guardar_rutas(self, rutas: list[dict], solicitudes: list[dict]):
        """Reemplaza rutas y solicitudes PENDIENTES (no toca las ya recibidas)."""
        with conexion() as c:
            insertar_rutas(c, self.org, rutas)
            c.execute("DELETE FROM solicitudes_documento WHERE organizacion_id = %s AND estado = 'pendiente' "
                      "AND origen = 'encuesta'", (self.org,))
            for s in solicitudes:
                c.execute("INSERT INTO solicitudes_documento (organizacion_id, ruta, catalogo_id, nombre, para_que, "
                          "prioridad, orden) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                          "ON CONFLICT (organizacion_id, catalogo_id) DO NOTHING",
                          (self.org, s["ruta"], s["id"], s["nombre"], s["para_que"], s["prioridad"], s["orden"]))

    def rutas(self) -> list[dict]:
        with conexion() as c:
            return c.execute("SELECT ruta, nombre, puntaje::float, criticidad, nivel, relevante, cupo_documentos "
                             "FROM rutas_organizacion WHERE organizacion_id = %s ORDER BY orden", (self.org,)).fetchall()

    def solicitudes(self, estado: str | None = None) -> list[dict]:
        sql = ("SELECT id::text, ruta, nombre, para_que, prioridad, origen, estado FROM solicitudes_documento "
               "WHERE organizacion_id = %s")
        args = [self.org]
        if estado:
            sql, args = sql + " AND estado = %s", args + [estado]
        with conexion() as c:
            return c.execute(sql + " ORDER BY orden, creado", args).fetchall()

    def solicitud(self, solicitud_id: str) -> dict | None:
        with conexion() as c:
            return c.execute("SELECT id::text, ruta, nombre, estado FROM solicitudes_documento "
                             "WHERE id = %s AND organizacion_id = %s", (solicitud_id, self.org)).fetchone()

    def agregar_solicitud(self, ruta: str, nombre: str, para_que: str, prioridad: int, origen: str) -> str:
        with conexion() as c:
            orden = c.execute("SELECT coalesce(max(orden), 0) + 1 AS o FROM solicitudes_documento "
                              "WHERE organizacion_id = %s", (self.org,)).fetchone()["o"]
            return str(c.execute(
                "INSERT INTO solicitudes_documento (organizacion_id, ruta, nombre, para_que, prioridad, orden, origen) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                (self.org, ruta, nombre, para_que, prioridad, orden, origen)).fetchone()["id"])

    # --- Plan y consumo ---------------------------------------------------------
    def politica(self) -> dict:
        from app import metodologia
        return metodologia.politica_carga((self.organizacion() or {}).get("plan"))

    def cambiar_plan(self, plan: str):
        with conexion() as c:
            c.execute("UPDATE organizaciones SET plan = %s WHERE id = %s", (plan, self.org))

    def registrar_consumo(self, modelo: str, entrada: int, salida: int, cache_lectura: int, cache_escritura: int):
        with conexion() as c:
            c.execute("INSERT INTO consumo_tokens (organizacion_id, modelo, entrada, salida, cache_lectura, "
                      "cache_escritura) VALUES (%s,%s,%s,%s,%s,%s)",
                      (self.org, modelo, entrada, salida, cache_lectura, cache_escritura))

    def consumo_mes(self) -> int:
        """Tokens del mes en curso: entrada + salida + caché (lectura y escritura)."""
        with conexion() as c:
            return int(c.execute(
                "SELECT coalesce(sum(entrada + salida + cache_lectura + cache_escritura), 0) AS t "
                "FROM consumo_tokens WHERE organizacion_id = %s AND creado >= date_trunc('month', now())",
                (self.org,)).fetchone()["t"])

    def estado_cupo(self):
        from app.ingesta.cuotas import EstadoCupo
        with conexion() as c:
            filas = c.execute("SELECT solicitud_id, sha256 FROM documentos WHERE organizacion_id = %s",
                              (self.org,)).fetchall()
        return EstadoCupo(total_cargados=len(filas),
                          libres_cargados=sum(1 for f in filas if f["solicitud_id"] is None),
                          hashes={f["sha256"] for f in filas if f["sha256"]})

    def documentos_md(self) -> list[dict]:
        with conexion() as c:
            return c.execute("SELECT nombre, tipo, ruta_trabajo, tokens, tokens_ficha, md_ruta, ficha_ruta "
                             "FROM documentos WHERE organizacion_id = %s ORDER BY creado", (self.org,)).fetchall()

    def documento_md(self, nombre: str) -> dict | None:
        with conexion() as c:
            return c.execute("SELECT nombre, md_ruta, ficha_ruta, tokens FROM documentos "
                             "WHERE organizacion_id = %s AND nombre = %s", (self.org, nombre)).fetchone()

    # --- Iniciativas, KPIs ------------------------------------------------------
    def crear_iniciativa(self, ini: dict) -> str:
        with conexion() as c:
            return str(c.execute(
                "INSERT INTO iniciativas (organizacion_id, titulo, descripcion, tipo, valor, esfuerzo, adopcion, "
                "riesgo, herramientas, origen) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                (self.org, ini["titulo"], ini.get("descripcion"), ini["tipo"], ini["valor"], ini["esfuerzo"],
                 ini["adopcion"], ini["riesgo"], ini.get("herramientas", []), ini.get("origen"))).fetchone()["id"])

    def iniciativas(self) -> list[dict]:
        with conexion() as c:
            return c.execute("SELECT id::text, titulo, tipo, valor, esfuerzo, adopcion, riesgo, puntaje, "
                             "cuadrante, ola, estado FROM iniciativas WHERE organizacion_id = %s", (self.org,)).fetchall()

    def guardar_priorizacion(self, priorizadas: list[dict]):
        with conexion() as c:
            for i in priorizadas:
                c.execute("UPDATE iniciativas SET puntaje=%s, cuadrante=%s, ola=%s WHERE id=%s AND organizacion_id=%s",
                          (i["puntaje"], i["cuadrante"], i["ola"], i["id"], self.org))

    def crear_kpi(self, kpi: dict) -> str:
        with conexion() as c:
            return str(c.execute(
                "INSERT INTO kpis (organizacion_id, iniciativa_id, nombre, unidad, linea_base, meta, frecuencia) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                (self.org, kpi.get("iniciativa_id"), kpi["nombre"], kpi.get("unidad"), kpi["linea_base"],
                 kpi["meta"], kpi.get("frecuencia"))).fetchone()["id"])

    def registrar_medicion(self, kpi_id: str, valor: float, nota: str | None):
        with conexion() as c:
            c.execute("INSERT INTO mediciones (organizacion_id, kpi_id, valor, nota) "
                      "SELECT %s, id, %s, %s FROM kpis WHERE id = %s AND organizacion_id = %s",
                      (self.org, valor, nota, kpi_id, self.org))

    def kpis_con_ultima_medicion(self) -> list[dict]:
        with conexion() as c:
            return c.execute(
                "SELECT k.id::text, k.nombre, k.unidad, k.linea_base::float, k.meta::float, "
                "(SELECT m.valor::float FROM mediciones m WHERE m.kpi_id = k.id ORDER BY m.fecha DESC, m.id DESC LIMIT 1) AS actual "
                "FROM kpis k WHERE k.organizacion_id = %s", (self.org,)).fetchall()

    # --- Conversación -----------------------------------------------------------
    def historial(self, limite: int = 40) -> list[dict]:
        with conexion() as c:
            filas = c.execute("SELECT rol, contenido FROM (SELECT * FROM mensajes WHERE organizacion_id = %s "
                              "ORDER BY id DESC LIMIT %s) t ORDER BY id", (self.org, limite)).fetchall()
            return [{"role": f["rol"], "content": f["contenido"]} for f in filas]

    def guardar_mensajes(self, mensajes: list[dict]):
        with conexion() as c:
            for m in mensajes:
                c.execute("INSERT INTO mensajes (organizacion_id, rol, contenido) VALUES (%s, %s, %s)",
                          (self.org, m["role"], json.dumps(m["content"], ensure_ascii=False)))


def crear_organizacion(nombre: str, sector: str | None) -> str:
    """Se crea sin plan: el plan se elige después de la encuesta."""
    with conexion() as c:
        return str(c.execute("INSERT INTO organizaciones (nombre, sector) VALUES (%s, %s) RETURNING id",
                             (nombre, sector)).fetchone()["id"])


# --- Escrituras compartidas con la conversión de diagnósticos (T13) -------------------------
def _preguntas_multiples() -> set[str]:
    return {p["id"] for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "multiple"}


def valor_a_texto(valor) -> str:
    """`respuestas_encuesta.valor` es texto: las listas (preguntas `multiple`) van como JSON."""
    return json.dumps(list(valor), ensure_ascii=False) if isinstance(valor, (list, tuple)) else str(valor)


def texto_a_valor(pregunta_id: str, texto: str):
    """Inverso de `valor_a_texto`: solo decodifica JSON en las preguntas `multiple` de la encuesta."""
    if pregunta_id not in _preguntas_multiples():
        return texto
    try:
        valor = json.loads(texto)
    except ValueError:
        valor = None
    if isinstance(valor, list):
        return [str(v) for v in valor]
    return [texto] if texto else []


def insertar_respuestas(c, organizacion_id: str, respuestas: dict, respondido_por: str | None) -> None:
    for pid, valor in respuestas.items():
        c.execute("INSERT INTO respuestas_encuesta (organizacion_id, pregunta_id, valor, respondido_por) "
                  "VALUES (%s, %s, %s, %s) ON CONFLICT (organizacion_id, pregunta_id) "
                  "DO UPDATE SET valor = EXCLUDED.valor, respondido_por = EXCLUDED.respondido_por",
                  (organizacion_id, pid, valor_a_texto(valor), respondido_por))


def insertar_rutas(c, organizacion_id: str, rutas: list[dict]) -> None:
    """Reemplaza las rutas de criticidad de la organización."""
    c.execute("DELETE FROM rutas_organizacion WHERE organizacion_id = %s", (organizacion_id,))
    for r in rutas:
        c.execute("INSERT INTO rutas_organizacion (organizacion_id, ruta, nombre, puntaje, criticidad, nivel, "
                  "relevante, orden, cupo_documentos) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                  (organizacion_id, r["ruta"], r["nombre"], r["puntaje"], r["criticidad"], r["nivel"],
                   r["relevante"], r["orden"], r["cupo_documentos"]))
