"""Lead score interno del diagnóstico público (spec 001, T05, REQ-7.1)."""
import copy

import pytest

from app import metodologia
from app.diagnostico import versiones
from app.diagnostico.lead_score import calcular, validar_politica
from app.diagnostico.motor import diagnosticar
from app.encuesta.puntuacion import preguntas_escala

MEJOR = {"ctx_tamano": "51-200", "ctx_rol": "Gerencia o dirección", "ctx_plazo": "0–3 meses"}
PEOR = {"ctx_tamano": "1-10", "ctx_rol": "Otro", "ctx_plazo": "Sin definir"}


def test_politica_valida_y_pesos_suman_100():
    politica = metodologia.lead_score()
    assert validar_politica(politica) == []
    assert sum(f["peso"] for f in politica["factores"].values()) == 100


def test_extremo_maximo():
    assert calcular(MEJOR, nivel=2)["puntaje"] == 100
    assert calcular(MEJOR, nivel=3)["puntaje"] == 100


def test_extremo_minimo():
    # 30×0.2 + 25×0.2 + 25×0 + 20×0.25 = 6 + 5 + 0 + 5 = 16
    assert calcular(PEOR, nivel=5)["puntaje"] == 16


def test_caso_intermedio_con_detalle():
    # 30×0.6 + 25×0.7 + 25×0.4 + 20×0.6 = 18 + 17.5 + 10 + 12 = 57.5 → 58 (redondeo hacia arriba en .5)
    r = calcular({"ctx_tamano": "11-50", "ctx_rol": "Líder de área", "ctx_plazo": "6–12 meses"}, nivel=1)
    assert r["puntaje"] == 58
    assert r["detalle"] == {"tamano": 18.0, "rol": 17.5, "plazo": 10.0, "madurez": 12.0}


def test_cambiar_un_peso_no_exige_codigo():
    politica = copy.deepcopy(metodologia.lead_score())
    politica["factores"]["tamano"]["peso"] = 40
    politica["factores"]["madurez"]["peso"] = 10
    assert validar_politica(politica) == []
    # 40×0.2 + 25×0.2 + 0 + 10×0.25 = 8 + 5 + 2.5 = 15.5 → 16
    assert calcular(PEOR, nivel=5, politica=politica)["puntaje"] == 16
    assert calcular(MEJOR, nivel=1, politica=politica)["puntaje"] == 96     # 40 + 25 + 25 + 6


@pytest.mark.parametrize("cambio, fragmento", [
    (lambda p: p["factores"]["rol"].update(peso=30), "suman"),
    (lambda p: p["factores"]["plazo"]["valores"].pop("Sin definir"), "Sin definir"),
    (lambda p: p["factores"]["tamano"]["valores"].update({"51-200": 1.4}), "entre 0 y 1"),
    (lambda p: p["factores"]["madurez"]["valores"].pop(5), "nivel 5"),
    (lambda p: p["factores"]["rol"].update(pregunta="ctx_inexistente"), "ctx_inexistente"),
])
def test_validador_detecta_errores(cambio, fragmento):
    politica = copy.deepcopy(metodologia.lead_score())
    cambio(politica)
    assert any(fragmento in e for e in validar_politica(politica)), validar_politica(politica)


def test_no_va_en_el_diagnostico_publico_pero_si_su_version():
    escalas = {p["id"]: 3 for p in preguntas_escala(metodologia.encuesta())}
    d = diagnosticar({**MEJOR, "ctx_sector": "Otro", "ctx_objetivo": "Decidir con datos",
                      "ctx_dolores": [], **escalas})
    assert "lead_score" not in d
    assert d["versiones"]["lead_score"]["version"] == metodologia.lead_score()["version"]
    assert "lead_score" in versiones.FUENTES
