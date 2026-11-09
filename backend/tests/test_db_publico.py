"""T07: migraciones y repositorio público contra Postgres real (`pytest -m db`, con `docker compose up -d db`).

Cada corrida usa bases temporales en el mismo servidor de DATABASE_URL y las borra al final.
"""
import json
import os
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from app import metodologia
from app.api import publico
from app.config import config
from app.db.migrar import migrar
from app.db.repositorio_publico import (
    Autorizacion, DatosRegistro, LimiteExcedido, NuevoRegistro, RepositorioPublico,
)
from app.diagnostico.motor import diagnosticar
from app.main import crear_app
from app.seguridad.limite import LimitadorPorIP

pytestmark = pytest.mark.db

BACKEND = Path(__file__).parents[1]
ESCALA = [p["id"] for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "escala"]
RESPUESTAS = {**{pid: 3 for pid in ESCALA}, "ctx_sector": "otro", "ctx_tamano": "Más de 1000", "ctx_rol": "gerencia",
              "ctx_objetivo": "reducir_costos", "ctx_dolores": [], "ctx_plazo": "0_3"}
DIAGNOSTICO = diagnosticar(RESPUESTAS)                  # inicial 90, peso del correo 10
TABLAS = "prospectos, autorizaciones, diagnosticos, registros_diagnostico, trabajos, citas, eventos_embudo, solicitudes_titular"


def _crear_base() -> tuple[str, str]:
    nombre = f"alix_prueba_{uuid.uuid4().hex}"
    with psycopg.connect(config.database_url, autocommit=True) as con:
        con.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nombre)))
    return nombre, make_conninfo(config.database_url, dbname=nombre)


def _borrar_base(nombre: str) -> None:
    with psycopg.connect(config.database_url, autocommit=True) as con:
        con.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(nombre)))


@pytest.fixture
def base_vacia():
    nombre, url = _crear_base()
    yield url
    _borrar_base(nombre)


@pytest.fixture(scope="module")
def base_migrada():
    nombre, url = _crear_base()
    migrar(url)
    yield url
    _borrar_base(nombre)


@pytest.fixture
def url(base_migrada):
    with psycopg.connect(base_migrada, autocommit=True) as con:
        con.execute(f"TRUNCATE {TABLAS} RESTART IDENTITY CASCADE")
    return base_migrada


@pytest.fixture
def repo(url) -> RepositorioPublico:
    return RepositorioPublico(url)


def _filas(url: str, consulta: str, *parametros) -> list[dict]:
    with psycopg.connect(url, row_factory=dict_row) as con:
        return con.execute(consulta, parametros).fetchall()


def _ejecutar(url: str, consulta: str, *parametros) -> None:
    with psycopg.connect(url) as con:
        con.execute(consulta, parametros)


def _registro(correo: str = "ana@empresa.co", nombre: str = "Ana Ruiz", clave: str | None = None,
              autorizaciones: list | None = None) -> NuevoRegistro:
    return NuevoRegistro(
        clave=clave or str(uuid.uuid4()),
        hash_cuerpo="hash-1",
        datos=DatosRegistro(correo=correo, nombre=nombre, organizacion="Empresa SAS", cargo="Gerente",
                            ciudad="Bogotá", telefono=None),
        respuestas=RESPUESTAS,
        diagnostico=DIAGNOSTICO,
        autorizaciones=autorizaciones if autorizaciones is not None else [
            Autorizacion("informe", "1.0", "Texto exacto de la finalidad 1", True),
            Autorizacion("contenido", "1.0", "Texto exacto de la finalidad 2", False),
        ],
    )


# --- Migraciones ----------------------------------------------------------------------------
def test_migrar_desde_vacio_crea_todo_y_es_idempotente(base_vacia):
    assert migrar(base_vacia) == ["000_base", "001_diagnostico_publico", "002_consola"]
    assert migrar(base_vacia) == []
    assert [f["version"] for f in _filas(base_vacia, "SELECT version FROM migraciones ORDER BY 1")] == [
        "000_base", "001_diagnostico_publico", "002_consola"]


def test_el_comando_corre_dos_veces_desde_vacio(base_vacia):
    entorno = {**os.environ, "DATABASE_URL": base_vacia, "PYTHONIOENCODING": "utf-8"}
    for esperado in ("000_base", "Sin migraciones pendientes"):
        salida = subprocess.run([sys.executable, "-m", "app.db.migrar"], cwd=BACKEND, env=entorno,
                                capture_output=True, text=True, encoding="utf-8")
        assert salida.returncode == 0, salida.stderr
        assert esperado in salida.stdout


def test_las_extensiones_y_tablas_quedan_creadas(base_vacia):
    migrar(base_vacia)
    extensiones = {f["extname"] for f in _filas(base_vacia, "SELECT extname FROM pg_extension")}
    assert {"vector", "pgcrypto", "citext"} <= extensiones
    tablas = {f["tablename"] for f in _filas(base_vacia, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
    assert {t.strip() for t in TABLAS.split(",")} | {"organizaciones", "fragmentos", "migraciones"} <= tablas


def test_una_migracion_que_falla_no_queda_a_medias(base_vacia, tmp_path):
    (tmp_path / "000_bien.sql").write_text("CREATE TABLE a (id int);", encoding="utf-8")
    (tmp_path / "001_mal.sql").write_text("CREATE TABLE b (id int); SELECT * FROM no_existe;", encoding="utf-8")
    with pytest.raises(psycopg.errors.UndefinedTable):
        migrar(base_vacia, tmp_path)
    tablas = {f["tablename"] for f in _filas(base_vacia, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
    assert "a" in tablas and "b" not in tablas
    assert [f["version"] for f in _filas(base_vacia, "SELECT version FROM migraciones")] == ["000_bien"]


# --- Registro -------------------------------------------------------------------------------
def test_registrar_guarda_diagnostico_con_puntajes_y_versiones(repo, url):
    resultado = repo.registrar(_registro())
    assert resultado.creado is True
    fila = _filas(url, "SELECT * FROM diagnosticos WHERE id = %s", resultado.diagnostico_id)[0]
    assert (fila["indice"], fila["nivel"], fila["sector"]) == (DIAGNOSTICO.indice, DIAGNOSTICO.nivel, "otro")
    assert (fila["lead_score_inicial"], fila["lead_score"], fila["peso_correo_verificado"]) == (90, 90, 10)
    assert fila["versiones"] == DIAGNOSTICO.versiones and "lead_score" in fila["versiones"]
    assert (fila["estado_informe"], fila["estado_agenda"]) == ("pendiente", "sin_agendar")
    assert fila["respuestas"] == RESPUESTAS and fila["hash_cuerpo"] == "hash-1"


def test_el_resultado_guardado_no_trae_el_lead_score(repo):
    # Es lo que se reenvía al prospecto en un reintento idempotente (REQ-7.1).
    clave = str(uuid.uuid4())
    repo.registrar(_registro(clave=clave))
    guardado = repo.buscar_por_clave(clave)
    assert guardado["resultado"]["indice"] == DIAGNOSTICO.indice
    assert "lead_score" not in json.dumps({k: v for k, v in guardado["resultado"].items() if k != "versiones"})


def test_autorizacion_guarda_evidencia_por_finalidad(repo, url):
    repo.registrar(_registro())
    filas = _filas(url, "SELECT * FROM autorizaciones ORDER BY finalidad")
    assert [(f["finalidad"], f["version_autorizacion"], f["texto_mostrado"], f["aceptada"]) for f in filas] == [
        ("contenido", "1.0", "Texto exacto de la finalidad 2", False),
        ("informe", "1.0", "Texto exacto de la finalidad 1", True),
    ]
    assert all(f["fecha"].utcoffset() is not None for f in filas)


def test_un_correo_repetido_no_sobrescribe_el_prospecto_y_guarda_otro_snapshot(repo, url):
    primero = repo.registrar(_registro(nombre="Ana Ruiz"))
    antes = _filas(url, "SELECT * FROM prospectos")
    segundo = repo.registrar(_registro(correo="ANA@empresa.co", nombre="Ana María Ruiz"))
    assert _filas(url, "SELECT * FROM prospectos") == antes and len(antes) == 1
    assert antes[0]["correo"] == "ana@empresa.co"
    nombres = {f["diagnostico_id"]: f["nombre"] for f in _filas(url, "SELECT * FROM registros_diagnostico")}
    assert (nombres[uuid.UUID(primero.diagnostico_id)], nombres[uuid.UUID(segundo.diagnostico_id)]) == (
        "Ana Ruiz", "Ana María Ruiz")


def test_encola_los_trabajos_solo_con_ids(repo, url):
    resultado = repo.registrar(_registro())
    trabajos = _filas(url, "SELECT * FROM trabajos ORDER BY id")
    assert [t["tipo"] for t in trabajos] == ["enviar_informe", "notificar_admin"]
    assert all(t["payload"] == {"diagnostico_id": resultado.diagnostico_id} for t in trabajos)
    assert all((t["estado"], t["intentos"]) == ("pendiente", 0) and t["proximo_intento"] for t in trabajos)


def test_correo_ya_verificado_nace_con_el_peso_en_el_actual(repo, url):
    repo.registrar(_registro())
    _ejecutar(url, "UPDATE prospectos SET correo_verificado = now()")
    resultado = repo.registrar(_registro())
    fila = _filas(url, "SELECT * FROM diagnosticos WHERE id = %s", resultado.diagnostico_id)[0]
    assert (fila["lead_score_inicial"], fila["lead_score"]) == (90, 100)


def test_un_fallo_no_deja_nada_a_medias(repo, url):
    malo = _registro(autorizaciones=[Autorizacion(None, "1.0", "texto", True)])
    with pytest.raises(psycopg.errors.NotNullViolation):
        repo.registrar(malo)
    for tabla in ("prospectos", "diagnosticos", "registros_diagnostico", "autorizaciones", "trabajos"):
        assert _filas(url, f"SELECT count(*) AS n FROM {tabla}")[0]["n"] == 0


# --- Límite por correo (REQ-3.10) -----------------------------------------------------------
def test_el_cuarto_diagnostico_del_correo_en_24_horas_se_rechaza(repo, url):
    for _ in range(3):
        repo.registrar(_registro())
    with pytest.raises(LimiteExcedido):
        repo.registrar(_registro(correo="Ana@Empresa.co"))
    assert _filas(url, "SELECT count(*) AS n FROM diagnosticos")[0]["n"] == 3
    assert _filas(url, "SELECT count(*) AS n FROM autorizaciones")[0]["n"] == 6
    repo.registrar(_registro(correo="otra@empresa.co"))      # otro correo no se ve afectado


def test_pasadas_las_24_horas_se_puede_volver(repo, url):
    for _ in range(3):
        repo.registrar(_registro())
    _ejecutar(url, "UPDATE diagnosticos SET creado = now() - interval '24 hours 1 minute'")
    assert repo.registrar(_registro()).creado is True


def test_el_limite_viene_de_la_configuracion(repo, monkeypatch):
    monkeypatch.setattr(config, "alix_max_diagnosticos_correo", 1)
    repo.registrar(_registro())
    with pytest.raises(LimiteExcedido):
        repo.registrar(_registro())


def test_concurrentes_no_superan_el_limite(url):
    def intentar(_):
        try:
            return RepositorioPublico(url).registrar(_registro()).creado
        except LimiteExcedido:
            return "limite"
    with ThreadPoolExecutor(6) as hilos:
        resultados = list(hilos.map(intentar, range(6)))
    assert sorted(map(str, resultados)) == ["True"] * 3 + ["limite"] * 3
    assert _filas(url, "SELECT count(*) AS n FROM diagnosticos")[0]["n"] == 3


# --- Idempotencia (REQ-3.11) ----------------------------------------------------------------
def test_buscar_clave_inexistente_no_devuelve_nada(repo):
    assert repo.buscar_por_clave(str(uuid.uuid4())) is None


def test_misma_clave_devuelve_el_mismo_sin_duplicar(repo, url):
    clave = str(uuid.uuid4())
    primero = repo.registrar(_registro(clave=clave))
    segundo = repo.registrar(_registro(clave=clave))
    assert (segundo.creado, segundo.diagnostico_id) == (False, primero.diagnostico_id)
    assert _filas(url, "SELECT count(*) AS n FROM trabajos")[0]["n"] == 2
    assert _filas(url, "SELECT count(*) AS n FROM autorizaciones")[0]["n"] == 2


def test_misma_clave_con_otro_correo_no_guarda_ese_correo(repo, url):
    # Sin autorización registrada, ese correo no puede quedar en la base (Ley 1581).
    clave = str(uuid.uuid4())
    primero = repo.registrar(_registro(clave=clave))
    segundo = repo.registrar(_registro(correo="otra@empresa.co", clave=clave))
    assert (segundo.creado, segundo.diagnostico_id) == (False, primero.diagnostico_id)
    assert [f["correo"] for f in _filas(url, "SELECT correo FROM prospectos")] == ["ana@empresa.co"]


def test_misma_clave_al_llegar_al_limite_no_da_error(repo):
    clave = str(uuid.uuid4())
    repo.registrar(_registro())
    repo.registrar(_registro())
    repo.registrar(_registro(clave=clave))
    assert repo.registrar(_registro(clave=clave)).creado is False


@pytest.mark.parametrize("correos", [["ana@empresa.co"] * 5, [f"p{i}@empresa.co" for i in range(5)]])
def test_misma_clave_concurrente_crea_un_solo_diagnostico(url, correos):
    clave = str(uuid.uuid4())
    with ThreadPoolExecutor(5) as hilos:
        resultados = list(hilos.map(lambda c: RepositorioPublico(url).registrar(_registro(correo=c, clave=clave)), correos))
    assert sum(r.creado for r in resultados) == 1
    assert len({r.diagnostico_id for r in resultados}) == 1
    assert _filas(url, "SELECT count(*) AS n FROM diagnosticos")[0]["n"] == 1
    assert _filas(url, "SELECT count(*) AS n FROM trabajos")[0]["n"] == 2
    assert _filas(url, "SELECT count(*) AS n FROM prospectos")[0]["n"] == 1


# --- Esquema para la supresión (T14) ----------------------------------------------------------
def test_borrar_el_prospecto_borra_sus_autorizaciones_y_conserva_el_diagnostico(repo, url):
    resultado = repo.registrar(_registro())
    _ejecutar(url, "DELETE FROM prospectos")
    assert _filas(url, "SELECT count(*) AS n FROM autorizaciones")[0]["n"] == 0
    fila = _filas(url, "SELECT prospecto_id FROM diagnosticos WHERE id = %s", resultado.diagnostico_id)[0]
    assert fila["prospecto_id"] is None


def test_los_trabajos_no_guardan_datos_personales(repo, url):
    datos = replace(_registro().datos, telefono="3001234567")
    repo.registrar(replace(_registro(), datos=datos))
    payloads = json.dumps([t["payload"] for t in _filas(url, "SELECT payload FROM trabajos")])
    for dato in (datos.correo, datos.nombre, datos.telefono, datos.organizacion):
        assert dato not in payloads


# --- POST /publico/diagnosticos contra Postgres (T08) -----------------------------------------
@pytest.fixture
def cliente_api(url) -> TestClient:
    aplicacion = crear_app(habilitar_consola=False)
    aplicacion.dependency_overrides[publico.obtener_repositorio] = lambda: RepositorioPublico(url)
    aplicacion.dependency_overrides[publico.obtener_verificador] = lambda: lambda token: True
    aplicacion.dependency_overrides[publico.obtener_limitador] = lambda: LimitadorPorIP(1000, 3600)
    return TestClient(aplicacion)


def _cuerpo_api(correo: str = "ana@empresa.co", nombre: str = "Ana Ruiz", acepta_contenido: bool = False) -> dict:
    return {
        "respuestas": RESPUESTAS,
        "registro": {"correo": correo, "nombre": nombre, "organizacion": "Empresa SAS", "cargo": "Gerente", "ciudad": "Bogotá"},
        "consentimiento": {"acepta_informe_contacto": True, "acepta_contenido": acepta_contenido,
                           "version_autorizacion": metodologia.politica_autorizacion()["vigente"]},
        "turnstile_token": "token",
    }


def _enviar_api(cliente: TestClient, cuerpo: dict, clave: str | None = None):
    return cliente.post("/publico/diagnosticos", json=cuerpo, headers={"Idempotency-Key": clave or str(uuid.uuid4())})


def test_api_dos_envios_iguales_dan_un_diagnostico_y_un_trabajo_de_cada_tipo(cliente_api, url):
    clave = str(uuid.uuid4())
    primero = _enviar_api(cliente_api, _cuerpo_api(), clave)
    segundo = _enviar_api(cliente_api, {**_cuerpo_api(), "turnstile_token": "otro"}, clave)
    assert (primero.status_code, segundo.status_code) == (201, 409)
    assert segundo.json() == primero.json()
    assert _filas(url, "SELECT count(*) AS n FROM diagnosticos")[0]["n"] == 1
    assert sorted(t["tipo"] for t in _filas(url, "SELECT tipo FROM trabajos")) == ["enviar_informe", "notificar_admin"]


def test_api_misma_clave_con_otro_cuerpo_responde_422(cliente_api, url):
    clave = str(uuid.uuid4())
    assert _enviar_api(cliente_api, _cuerpo_api(), clave).status_code == 201
    assert _enviar_api(cliente_api, _cuerpo_api(correo="otra@empresa.co"), clave).status_code == 422
    assert [p["correo"] for p in _filas(url, "SELECT correo FROM prospectos")] == ["ana@empresa.co"]


def test_api_guarda_snapshot_sin_sobrescribir_el_prospecto(cliente_api, url):
    assert _enviar_api(cliente_api, _cuerpo_api(nombre="Ana Ruiz")).status_code == 201
    assert _enviar_api(cliente_api, _cuerpo_api(correo="ANA@empresa.co", nombre="Ana R. Otra")).status_code == 201
    assert [p["correo"] for p in _filas(url, "SELECT correo FROM prospectos")] == ["ana@empresa.co"]
    nombres = {r["nombre"] for r in _filas(url, "SELECT nombre FROM registros_diagnostico")}
    assert nombres == {"Ana Ruiz", "Ana R. Otra"}


def test_api_guarda_el_texto_de_la_autorizacion_resuelto_en_el_servidor(cliente_api, url):
    assert _enviar_api(cliente_api, _cuerpo_api(acepta_contenido=False)).status_code == 201
    politica = metodologia.politica_autorizacion()
    finalidades = politica["versiones"][politica["vigente"]]["finalidades"]
    filas = {f["finalidad"]: f for f in _filas(url, "SELECT * FROM autorizaciones")}
    assert filas["informe"]["texto_mostrado"] == finalidades["informe"]["texto"] and filas["informe"]["aceptada"] is True
    assert filas["contenido"]["texto_mostrado"] == finalidades["contenido"]["texto"] and filas["contenido"]["aceptada"] is False
    assert filas["informe"]["version_autorizacion"] == politica["vigente"]


def test_api_cuarto_diagnostico_del_correo_responde_429(cliente_api, url):
    for _ in range(3):
        assert _enviar_api(cliente_api, _cuerpo_api()).status_code == 201
    assert _enviar_api(cliente_api, _cuerpo_api()).status_code == 429
    assert _filas(url, "SELECT count(*) AS n FROM diagnosticos")[0]["n"] == 3


def test_api_la_base_guarda_versiones_y_puntaje_pero_la_respuesta_no(cliente_api, url):
    respuesta = _enviar_api(cliente_api, _cuerpo_api())
    fila = _filas(url, "SELECT versiones, lead_score_inicial FROM diagnosticos")[0]
    assert "lead_score" in fila["versiones"] and fila["lead_score_inicial"] == DIAGNOSTICO.lead_score_inicial
    assert "lead_score" not in respuesta.text and "versiones" not in respuesta.text
