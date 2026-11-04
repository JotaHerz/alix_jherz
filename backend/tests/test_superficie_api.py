"""T06: en producción solo responden /publico/* y /admin/* (spec C8 y C21, ADR-003, CLAUDE.md regla 9)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import config as modulo_config
from app.config import Configuracion
from app.main import crear_app

APAGADAS = [
    ("GET", "/salud"), ("GET", "/planes"), ("GET", "/encuesta"),
    ("GET", "/docs"), ("GET", "/redoc"), ("GET", "/docs/oauth2-redirect"), ("GET", "/openapi.json"),
    ("GET", "/organizaciones"), ("POST", "/organizaciones"),
    ("POST", "/organizaciones/org-1/encuesta"), ("POST", "/organizaciones/org-1/conversar"),
    ("POST", "/organizaciones/org-1/documentos"), ("PUT", "/organizaciones/org-1/plan"),
    ("GET", "/organizaciones/org-1/estado"), ("POST", "/organizaciones/org-1/fases/1/aprobar"),
]


def _rutas(aplicacion: FastAPI) -> set[tuple[str, str]]:
    """Con openapi() y no con app.routes: FastAPI reciente envuelve ahí los routers incluidos."""
    return {(metodo.upper(), ruta) for ruta, metodos in aplicacion.openapi()["paths"].items() for metodo in metodos}


@pytest.fixture
def produccion() -> TestClient:
    return TestClient(crear_app(habilitar_consola=False))


@pytest.fixture
def desarrollo() -> TestClient:
    return TestClient(crear_app(habilitar_consola=True))


# --- Variable de entorno --------------------------------------------------------------------
def test_sin_definir_la_consola_queda_apagada(monkeypatch):
    monkeypatch.delenv("ALIX_HABILITAR_CONSOLA", raising=False)
    assert Configuracion(_env_file=None).alix_habilitar_consola is False


@pytest.mark.parametrize("valor, esperado", [("false", False), ("true", True)])
def test_la_variable_decide(monkeypatch, valor, esperado):
    monkeypatch.setenv("ALIX_HABILITAR_CONSOLA", valor)
    assert Configuracion(_env_file=None).alix_habilitar_consola is esperado


def test_un_valor_invalido_impide_arrancar(monkeypatch):
    # Mejor no arrancar que adivinar si la consola debe quedar expuesta.
    monkeypatch.setenv("ALIX_HABILITAR_CONSOLA", "quizas")
    with pytest.raises(ValueError):
        Configuracion(_env_file=None)


@pytest.mark.parametrize("habilitada, codigo", [(False, 404), (True, 200)])
def test_crear_app_sin_argumento_usa_la_configuracion(monkeypatch, habilitada, codigo):
    monkeypatch.setattr(modulo_config.config, "alix_habilitar_consola", habilitada)
    assert TestClient(crear_app()).get("/salud").status_code == codigo


# --- Apagada ---------------------------------------------------------------------------------
@pytest.mark.parametrize("metodo, ruta", APAGADAS)
def test_apagada_da_404(produccion, metodo, ruta):
    assert produccion.request(metodo, ruta).status_code == 404


def test_apagada_solo_monta_publico_y_admin():
    rutas = _rutas(crear_app(habilitar_consola=False))
    assert ("GET", "/publico/salud") in rutas
    assert [r for r in rutas if not r[1].startswith(("/publico/", "/admin/"))] == []


def test_salud_publica_no_revela_nada_mas(produccion):
    respuesta = produccion.get("/publico/salud")
    assert respuesta.status_code == 200 and respuesta.json() == {"ok": True}


# --- Encendida: la consola sigue funcionando para desarrollo -----------------------------------
@pytest.mark.parametrize("ruta", ["/salud", "/planes", "/encuesta", "/docs", "/openapi.json", "/publico/salud"])
def test_encendida_responde(desarrollo, ruta):
    assert desarrollo.get(ruta).status_code == 200


def test_encendida_conserva_todas_las_rutas_de_la_consola():
    rutas = _rutas(crear_app(habilitar_consola=True))
    assert {
        ("GET", "/salud"), ("GET", "/planes"), ("GET", "/encuesta"), ("POST", "/organizaciones"),
        ("GET", "/organizaciones/{org_id}/recomendacion-plan"), ("PUT", "/organizaciones/{org_id}/plan"),
        ("POST", "/organizaciones/{org_id}/documentos"), ("POST", "/organizaciones/{org_id}/encuesta"),
        ("GET", "/organizaciones/{org_id}/plan-documental"), ("GET", "/organizaciones/{org_id}/consumo"),
        ("POST", "/organizaciones/{org_id}/conversar"), ("GET", "/organizaciones/{org_id}/estado"),
        ("POST", "/organizaciones/{org_id}/fases/{fase}/aprobar"), ("GET", "/organizaciones/{org_id}/valor"),
    } <= rutas


def test_la_documentacion_no_expone_rutas_si_esta_apagada():
    assert crear_app(habilitar_consola=False).openapi_url is None
