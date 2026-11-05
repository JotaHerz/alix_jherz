"""T13: filtros y conversión contra Postgres real (`pytest -m db`), con la consola apagada (REQ-7.3, 10.1, 10.2)."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app.api import admin
from app.config import config
from app.db.repositorio import Repositorio
from app.db.repositorio_admin import DiagnosticoSinDatos, DiagnosticoYaConvertido, Filtros, RepositorioAdmin
from app.encuesta.puntuacion import faltantes
from app.main import crear_app
from app.rutas.criticidad import desde_respuestas
from app.seguridad import sesion_admin
from app.seguridad.limite import LimitadorPorIP
from test_db_publico import RESPUESTAS, _ejecutar, _filas, _registro, base_migrada, repo, url  # noqa: F401  (fixtures)

pytestmark = pytest.mark.db

MULTIPLES = {**RESPUESTAS, "ctx_dolores": ["reportes", "inventario"]}
CONTRASENA = "una-contraseña-larga"


@pytest.fixture
def admin_repo(url) -> RepositorioAdmin:
    return RepositorioAdmin(url)


@pytest.fixture
def cliente(url, monkeypatch) -> TestClient:
    monkeypatch.setattr(config, "admin_hash", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(CONTRASENA))
    monkeypatch.setattr(config, "sesion_secreto", "s" * 40)
    monkeypatch.setattr(config, "admin_correo", "admin@ejemplo.co")
    sesion_admin.olvidar_revocadas()
    app = crear_app(habilitar_consola=False)
    app.dependency_overrides[admin.obtener_repositorio] = lambda: RepositorioAdmin(url)
    app.dependency_overrides[admin.obtener_limitador_login] = lambda: LimitadorPorIP(5, 900)
    cliente = TestClient(app, base_url="https://testserver")
    assert cliente.post("/admin/login", data={"contrasena": CONTRASENA}, follow_redirects=False).status_code == 303
    return cliente


def _crear(repo, correo: str = "ana@empresa.co", respuestas: dict | None = None) -> str:
    registro = replace(_registro(correo=correo), respuestas=respuestas or RESPUESTAS)
    return repo.registrar(registro).diagnostico_id


def _ids(resultado: dict) -> set[str]:
    return {str(d["id"]) for d in resultado["diagnosticos"]}


# --- Filtros ----------------------------------------------------------------------------------------
def test_sin_filtros_trae_todo_del_mas_reciente_al_mas_antiguo(admin_repo, repo, url):
    primero, segundo = _crear(repo, "a@x.co"), _crear(repo, "b@x.co")
    _ejecutar(url, "UPDATE diagnosticos SET creado = now() - interval '1 day' WHERE id = %s", primero)
    resultado = admin_repo.listar(Filtros(), 1, 50)
    assert resultado["total"] == 2
    assert [str(d["id"]) for d in resultado["diagnosticos"]] == [segundo, primero]
    fila = resultado["diagnosticos"][0]
    assert fila["correo"] == "b@x.co" and fila["nombre"] == "Ana Ruiz" and fila["organizacion"] == "Empresa SAS"


def test_filtra_por_sector(admin_repo, repo, url):
    salud, otro = _crear(repo, "a@x.co"), _crear(repo, "b@x.co")
    _ejecutar(url, "UPDATE diagnosticos SET sector = 'salud' WHERE id = %s", salud)
    assert _ids(admin_repo.listar(Filtros(sector="salud"), 1, 50)) == {salud}
    assert _ids(admin_repo.listar(Filtros(sector="otro"), 1, 50)) == {otro}


def test_filtra_por_nivel(admin_repo, repo, url):
    uno, dos = _crear(repo, "a@x.co"), _crear(repo, "b@x.co")
    _ejecutar(url, "UPDATE diagnosticos SET nivel = 1 WHERE id = %s", uno)
    _ejecutar(url, "UPDATE diagnosticos SET nivel = 4 WHERE id = %s", dos)
    assert _ids(admin_repo.listar(Filtros(nivel=4), 1, 50)) == {dos}


def test_filtra_y_muestra_el_lead_score_actual_no_el_inicial(admin_repo, repo, url):
    verificado, sin_verificar = _crear(repo, "a@x.co"), _crear(repo, "b@x.co")
    _ejecutar(url, "UPDATE diagnosticos SET lead_score_inicial = 60, lead_score = 70 WHERE id = %s", verificado)
    _ejecutar(url, "UPDATE diagnosticos SET lead_score_inicial = 60, lead_score = 60 WHERE id = %s", sin_verificar)
    resultado = admin_repo.listar(Filtros(score_min=70), 1, 50)
    assert _ids(resultado) == {verificado} and resultado["diagnosticos"][0]["lead_score"] == 70
    assert _ids(admin_repo.listar(Filtros(score_min=71), 1, 50)) == set()


@pytest.mark.parametrize("informe, agenda, estado", [
    ("pendiente", "sin_agendar", "registrado"),
    ("reemplazado", "sin_agendar", "registrado"),
    ("enviado", "sin_agendar", "informe_entregado"),
    ("no_entregado", "sin_agendar", "informe_no_entregado"),
    ("enviado", "agendada", "sesion_agendada"),
    ("no_entregado", "agendada", "sesion_agendada"),
])
def test_cada_fila_tiene_un_solo_estado(admin_repo, repo, url, informe, agenda, estado):
    otro = _crear(repo, "otro@x.co")
    _ejecutar(url, "UPDATE diagnosticos SET estado_informe = 'pendiente', estado_agenda = 'sin_agendar' WHERE id = %s", otro)
    diagnostico = _crear(repo, "a@x.co")
    _ejecutar(url, "UPDATE diagnosticos SET estado_informe = %s, estado_agenda = %s WHERE id = %s", informe, agenda, diagnostico)
    resultado = admin_repo.listar(Filtros(estado=estado), 1, 50)
    assert diagnostico in _ids(resultado)
    fila = next(d for d in resultado["diagnosticos"] if str(d["id"]) == diagnostico)
    assert fila["estado"] == estado
    for distinto in {"registrado", "informe_entregado", "informe_no_entregado", "sesion_agendada"} - {estado}:
        assert diagnostico not in _ids(admin_repo.listar(Filtros(estado=distinto), 1, 50))


def test_los_filtros_se_combinan(admin_repo, repo, url):
    si, no_sector, no_score = _crear(repo, "a@x.co"), _crear(repo, "b@x.co"), _crear(repo, "c@x.co")
    _ejecutar(url, "UPDATE diagnosticos SET sector = 'salud', lead_score = 80 WHERE id = %s", si)
    _ejecutar(url, "UPDATE diagnosticos SET sector = 'agro', lead_score = 80 WHERE id = %s", no_sector)
    _ejecutar(url, "UPDATE diagnosticos SET sector = 'salud', lead_score = 10 WHERE id = %s", no_score)
    assert _ids(admin_repo.listar(Filtros(sector="salud", score_min=50), 1, 50)) == {si}


def test_un_filtro_con_comillas_no_rompe_la_consulta(admin_repo, repo):
    _crear(repo)
    assert admin_repo.listar(Filtros(sector="x' OR '1'='1"), 1, 50)["total"] == 0


def test_pagina_sin_perder_el_total(admin_repo, repo):
    creados = {_crear(repo, f"{i}@x.co") for i in range(3)}
    paginas = [admin_repo.listar(Filtros(), p, 2) for p in (1, 2, 3)]
    assert [p["total"] for p in paginas] == [3, 3, 3]
    assert [len(p["diagnosticos"]) for p in paginas] == [2, 1, 0]
    assert _ids(paginas[0]) | _ids(paginas[1]) == creados


def test_un_diagnostico_sin_titular_sigue_en_la_lista_sin_datos_personales(admin_repo, repo, url):
    diagnostico = _crear(repo)
    _ejecutar(url, "DELETE FROM registros_diagnostico WHERE diagnostico_id = %s", diagnostico)
    _ejecutar(url, "DELETE FROM prospectos")
    fila = admin_repo.listar(Filtros(), 1, 50)["diagnosticos"][0]
    assert str(fila["id"]) == diagnostico and fila["correo"] is None and fila["nombre"] is None


# --- Detalle ----------------------------------------------------------------------------------------
def test_el_detalle_reune_diagnostico_snapshot_autorizaciones_y_citas(admin_repo, repo, url):
    diagnostico = _crear(repo)
    _ejecutar(url, "INSERT INTO citas (diagnostico_id, proveedor_ref, estado) VALUES (%s, 'cal-1', 'confirmada')", diagnostico)
    d = admin_repo.detalle(diagnostico)
    assert d["correo"] == "ana@empresa.co" and d["cargo"] == "Gerente" and d["ciudad"] == "Bogotá"
    assert d["lead_score"] == 90 and d["lead_score_inicial"] == 90 and d["respuestas"] == RESPUESTAS
    assert {(a["finalidad"], a["aceptada"]) for a in d["autorizaciones"]} == {("informe", True), ("contenido", False)}
    assert [c["proveedor_ref"] for c in d["citas"]] == ["cal-1"]
    assert "hash_cuerpo" not in d and "clave_idempotencia" not in d


def test_el_detalle_no_mezcla_autorizaciones_de_otro_titular(admin_repo, repo):
    diagnostico = _crear(repo, "a@x.co")
    _crear(repo, "b@x.co")
    assert len(admin_repo.detalle(diagnostico)["autorizaciones"]) == 2


def test_el_detalle_de_un_diagnostico_suprimido_se_puede_ver(cliente, repo, url):
    diagnostico = _crear(repo)
    _ejecutar(url, "DELETE FROM registros_diagnostico WHERE diagnostico_id = %s", diagnostico)
    _ejecutar(url, "DELETE FROM prospectos")
    cuerpo = cliente.get(f"/admin/diagnosticos/{diagnostico}").json()
    assert cuerpo["correo"] is None and cuerpo["nombre"] is None and cuerpo["autorizaciones"] == []
    html = cliente.get(f"/admin/diagnosticos/{diagnostico}/ver")
    assert html.status_code == 200 and "(suprimido)" in html.text and "Ana Ruiz" not in html.text


def test_detalle_inexistente_es_none(admin_repo):
    assert admin_repo.detalle(str(uuid.uuid4())) is None


# --- Conversión -------------------------------------------------------------------------------------
def test_convertir_crea_la_organizacion_sin_plan_y_copia_todas_las_respuestas(admin_repo, repo, url, monkeypatch):
    monkeypatch.setattr(config, "database_url", url)
    diagnostico = _crear(repo, respuestas=MULTIPLES)
    org = admin_repo.convertir(diagnostico, "admin@ejemplo.co")

    fila = _filas(url, "SELECT nombre, sector, plan FROM organizaciones WHERE id = %s", org)[0]
    assert fila == {"nombre": "Empresa SAS", "sector": "otro", "plan": None}
    copiadas = Repositorio(org).respuestas()
    assert copiadas["ctx_dolores"] == ["reportes", "inventario"]        # múltiple: ida y vuelta como lista
    assert {k: str(v) for k, v in copiadas.items() if k != "ctx_dolores"} == {
        k: str(v) for k, v in MULTIPLES.items() if k != "ctx_dolores"}
    assert faltantes(copiadas) == []                                     # no hay que repetir la encuesta
    assert desde_respuestas(copiadas)["recomendacion_plan"]["recomendado"] == (
        desde_respuestas(MULTIPLES)["recomendacion_plan"]["recomendado"])


def test_convertir_registra_quien_y_desde_que_diagnostico(admin_repo, repo, url):
    diagnostico = _crear(repo)
    org = admin_repo.convertir(diagnostico, "admin@ejemplo.co")
    fila = _filas(url, "SELECT organizacion_id, convertido_por FROM diagnosticos WHERE id = %s", diagnostico)[0]
    assert str(fila["organizacion_id"]) == org and fila["convertido_por"] == "admin@ejemplo.co"
    origen = _filas(url, "SELECT DISTINCT respondido_por FROM respuestas_encuesta WHERE organizacion_id = %s", org)
    assert origen == [{"respondido_por": f"diagnostico:{diagnostico}"}]


def test_convertir_no_copia_datos_personales(admin_repo, repo, url):
    org = admin_repo.convertir(_crear(repo), "admin@ejemplo.co")
    texto = str(_filas(url, "SELECT * FROM respuestas_encuesta WHERE organizacion_id = %s", org))
    texto += str(_filas(url, "SELECT * FROM organizaciones WHERE id = %s", org))
    assert "ana@empresa.co" not in texto and "Ana Ruiz" not in texto


def test_convertir_dos_veces_no_crea_otra_organizacion(admin_repo, repo, url):
    diagnostico = _crear(repo)
    antes = len(_filas(url, "SELECT id FROM organizaciones"))      # la limpieza entre pruebas no vacía esta tabla
    org = admin_repo.convertir(diagnostico, "admin@ejemplo.co")
    with pytest.raises(DiagnosticoYaConvertido) as error:
        admin_repo.convertir(diagnostico, "otro@ejemplo.co")
    assert error.value.organizacion_id == org
    assert len(_filas(url, "SELECT id FROM organizaciones")) == antes + 1
    assert _filas(url, "SELECT convertido_por FROM diagnosticos")[0]["convertido_por"] == "admin@ejemplo.co"


def test_dos_conversiones_simultaneas_crean_una_sola_organizacion(admin_repo, repo, url):
    diagnostico = _crear(repo)
    antes = len(_filas(url, "SELECT id FROM organizaciones"))

    def intentar(_):
        try:
            return admin_repo.convertir(diagnostico, "admin@ejemplo.co")
        except DiagnosticoYaConvertido:
            return None

    with ThreadPoolExecutor(4) as hilos:
        resultados = list(hilos.map(intentar, range(4)))
    assert len([r for r in resultados if r]) == 1
    assert len(_filas(url, "SELECT id FROM organizaciones")) == antes + 1


def test_un_diagnostico_suprimido_no_se_convierte_y_no_deja_rastro(admin_repo, repo, url):
    diagnostico = _crear(repo)
    antes = len(_filas(url, "SELECT id FROM organizaciones"))
    _ejecutar(url, "DELETE FROM registros_diagnostico WHERE diagnostico_id = %s", diagnostico)
    with pytest.raises(DiagnosticoSinDatos):
        admin_repo.convertir(diagnostico, "admin@ejemplo.co")
    assert len(_filas(url, "SELECT id FROM organizaciones")) == antes


def test_convertir_uno_inexistente_lanza_lookup(admin_repo):
    with pytest.raises(LookupError):
        admin_repo.convertir(str(uuid.uuid4()), "admin@ejemplo.co")


# --- De punta a punta por HTTP, con la consola apagada ------------------------------------------------
def test_flujo_completo_con_la_consola_apagada(cliente, repo, url, monkeypatch):
    monkeypatch.setattr(config, "database_url", url)
    diagnostico = _crear(repo, respuestas=MULTIPLES)

    listado = cliente.get("/admin/diagnosticos", params={"score_min": 90, "estado": "registrado"}).json()
    assert [d["id"] for d in listado["diagnosticos"]] == [diagnostico] and listado["diagnosticos"][0]["lead_score"] == 90

    antes = cliente.get(f"/admin/diagnosticos/{diagnostico}").json()
    assert antes["organizacion_id"] is None and antes["recomendacion_plan"]["recomendado"]

    convertido = cliente.post(f"/admin/diagnosticos/{diagnostico}/convertir")
    assert convertido.status_code == 201
    org = convertido.json()["organizacion_id"]

    despues = cliente.get(f"/admin/diagnosticos/{diagnostico}").json()
    assert despues["organizacion_id"] == org and despues["convertido_por"] == "admin@ejemplo.co"
    assert despues["recomendacion_plan"] == antes["recomendacion_plan"]
    assert Repositorio(org).respuestas()["ctx_dolores"] == ["reportes", "inventario"]
    assert cliente.post(f"/admin/diagnosticos/{diagnostico}/convertir").status_code == 409
    assert cliente.get("/organizaciones").status_code == 404

    html = cliente.get("/admin/", params={"score_min": 90}).text
    assert "Ana Ruiz" in html and ">90<" in html
