"""Migración 002 de la consola del consultor (spec 002, T01). Corre contra Postgres en bases temporales: `pytest -m db`."""
import shutil
import uuid

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from app.config import config
from app.db.migrar import DIR_MIGRACIONES, migrar

pytestmark = pytest.mark.db


@pytest.fixture
def base_vacia():
    nombre = f"alix_prueba_{uuid.uuid4().hex}"
    with psycopg.connect(config.database_url, autocommit=True) as con:
        con.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nombre)))
    yield make_conninfo(config.database_url, dbname=nombre)
    with psycopg.connect(config.database_url, autocommit=True) as con:
        con.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(nombre)))


def _filas(url: str, consulta: str, *parametros) -> list[dict]:
    with psycopg.connect(url, row_factory=dict_row) as con:
        return con.execute(consulta, parametros).fetchall()


def _ejecutar(url: str, consulta: str, *parametros) -> None:
    with psycopg.connect(url, autocommit=True) as con:
        con.execute(consulta, parametros)


def _columnas(url: str, tabla: str) -> dict[str, dict]:
    return {f["column_name"]: f for f in _filas(
        url, "SELECT column_name, is_nullable, column_default, data_type FROM information_schema.columns "
             "WHERE table_schema = 'public' AND table_name = %s", tabla)}


def _organizacion(url: str, **campos) -> str:
    columnas = ["nombre", *campos]
    consulta = sql.SQL("INSERT INTO organizaciones ({}) VALUES ({}) RETURNING id").format(
        sql.SQL(", ").join(map(sql.Identifier, columnas)), sql.SQL(", ").join(sql.Placeholder() * len(columnas)))
    with psycopg.connect(url, autocommit=True, row_factory=dict_row) as con:
        return str(con.execute(consulta, ["Org ficticia", *campos.values()]).fetchone()["id"])


def test_la_002_se_aplica_una_sola_vez(base_vacia):
    assert migrar(base_vacia)[-1] == "002_consola"
    assert migrar(base_vacia) == []


def test_las_columnas_nuevas_existen(base_vacia):
    migrar(base_vacia)
    org = _columnas(base_vacia, "organizaciones")
    assert org["tipo"]["is_nullable"] == "NO" and "cliente" in org["tipo"]["column_default"]
    assert org["turno_desde"]["is_nullable"] == "YES"
    docs = _columnas(base_vacia, "documentos")
    assert {"markdown", "ficha"} <= docs.keys()
    assert docs["ruta"]["is_nullable"] == "YES"
    assert _columnas(base_vacia, "fragmentos")["tsv"]["data_type"] == "tsvector"
    reg = _columnas(base_vacia, "registros")
    assert reg["fuente_ref"]["data_type"] == "jsonb" and reg["fuente_verificada"]["is_nullable"] == "NO"
    assert {"atendido_por", "atendido"} <= _columnas(base_vacia, "requerimientos").keys()
    assert _columnas(base_vacia, "mensajes")["turno"]["data_type"] == "uuid"


def test_una_organizacion_nueva_es_de_cliente_y_el_tipo_se_restringe(base_vacia):
    migrar(base_vacia)
    org_id = _organizacion(base_vacia)
    assert _filas(base_vacia, "SELECT tipo FROM organizaciones WHERE id = %s", org_id)[0]["tipo"] == "cliente"
    assert _filas(base_vacia, "SELECT tipo FROM organizaciones WHERE id = %s",
                  _organizacion(base_vacia, tipo="prueba"))[0]["tipo"] == "prueba"
    with pytest.raises(psycopg.errors.CheckViolation):
        _organizacion(base_vacia, tipo="demo")


def test_la_busqueda_lexica_usa_el_indice_y_el_espanol(base_vacia):
    migrar(base_vacia)
    indices = {f["indexdef"] for f in _filas(base_vacia, "SELECT indexdef FROM pg_indexes WHERE tablename = 'fragmentos'")}
    assert any("gin (tsv)" in i for i in indices)
    org_id = _organizacion(base_vacia, tipo="prueba")
    with psycopg.connect(base_vacia, autocommit=True, row_factory=dict_row) as con:
        doc_id = con.execute("INSERT INTO documentos (organizacion_id, nombre, tipo) VALUES (%s, 'informe.pdf', 'pdf') "
                             "RETURNING id", (org_id,)).fetchone()["id"]
        con.execute("INSERT INTO fragmentos (organizacion_id, documento_id, orden, texto) VALUES (%s, %s, 1, %s)",
                    (org_id, doc_id, "Los pedidos se digitan manualmente desde WhatsApp"))
    # La raíz en español une "pedido" con "pedidos" y "digitar" con "digitan".
    encontrados = _filas(base_vacia, "SELECT count(*) AS n FROM fragmentos WHERE organizacion_id = %s "
                                     "AND tsv @@ plainto_tsquery('spanish', 'pedido digitar')", org_id)
    assert encontrados[0]["n"] == 1


def test_los_registros_del_sistema_quedan_verificados_y_los_de_alix_no(base_vacia, tmp_path):
    # Se aplican 000 y 001, se crean registros como los de antes y luego se aplica 002.
    for archivo in sorted(DIR_MIGRACIONES.glob("*.sql"))[:2]:
        shutil.copy(archivo, tmp_path / archivo.name)
    migrar(base_vacia, tmp_path)
    org_id = _organizacion(base_vacia)
    for tipo in ("encuesta_completa", "eleccion_plan", "hallazgo"):
        _ejecutar(base_vacia, "INSERT INTO registros (organizacion_id, fase, tipo, titulo, fuente) "
                              "VALUES (%s, 1, %s, 't', 'f')", org_id, tipo)
    assert migrar(base_vacia) == ["002_consola"]
    filas = {f["tipo"]: f for f in _filas(base_vacia, "SELECT tipo, fuente_verificada, fuente_ref FROM registros")}
    assert filas["encuesta_completa"]["fuente_verificada"] and filas["eleccion_plan"]["fuente_verificada"]
    assert filas["encuesta_completa"]["fuente_ref"] == {"tipo": "sistema"}
    assert not filas["hallazgo"]["fuente_verificada"] and filas["hallazgo"]["fuente_ref"] is None
