"""Routers de la API y consola apagada en producción (spec 001, T06, C8, ADR-003)."""
import pytest
from fastapi.testclient import TestClient

from app.config import Configuracion
from app.main import crear_app

RUTAS_CONSOLA = [
    ("post", "/organizaciones", {"nombre": "X"}),
    ("get", "/organizaciones/abc/recomendacion-plan", None),
    ("put", "/organizaciones/abc/plan", {"plan": "esencial"}),
    ("post", "/organizaciones/abc/encuesta", {"respuestas": {}}),
    ("post", "/organizaciones/abc/conversar", {"mensaje": "hola"}),
    ("get", "/organizaciones/abc/estado", None),
    ("get", "/encuesta", None),
    ("get", "/planes", None),
]


def _rutas(app) -> set[str]:
    return set(app.openapi()["paths"])          # los routers incluidos no exponen .path en app.routes


@pytest.fixture
def sin_consola():
    return TestClient(crear_app(habilitar_consola=False))


@pytest.mark.parametrize("metodo, ruta, cuerpo", RUTAS_CONSOLA)
def test_consola_apagada_responde_404(sin_consola, metodo, ruta, cuerpo):
    r = sin_consola.request(metodo.upper(), ruta, json=cuerpo)
    assert r.status_code == 404


def test_salud_siempre_disponible(sin_consola):
    assert sin_consola.get("/salud").status_code == 200


def test_consola_encendida_monta_sus_rutas():
    rutas = _rutas(crear_app(habilitar_consola=True))
    assert {"/organizaciones", "/organizaciones/{org_id}/plan", "/encuesta", "/planes"} <= rutas


def test_encuesta_con_consola_encendida():
    cliente = TestClient(crear_app(habilitar_consola=True))
    assert cliente.get("/encuesta").json()["version"] == 3


def test_sin_consola_no_queda_ninguna_ruta_de_organizaciones():
    assert not any(r.startswith("/organizaciones") for r in _rutas(crear_app(habilitar_consola=False)))


def test_por_defecto_la_consola_esta_apagada(monkeypatch):
    monkeypatch.delenv("ALIX_HABILITAR_CONSOLA", raising=False)
    assert Configuracion(_env_file=None).alix_habilitar_consola is False


def test_la_variable_de_entorno_enciende_la_consola(monkeypatch):
    monkeypatch.setenv("ALIX_HABILITAR_CONSOLA", "true")
    assert Configuracion(_env_file=None).alix_habilitar_consola is True
