"""Motor del diagnóstico público (spec 001, T03): índice, nivel, fortalezas, bloqueantes, versiones."""
import json
from pathlib import Path

import pytest
import yaml

from app import metodologia
from app.diagnostico import versiones
from app.diagnostico.motor import ErrorValidacion, diagnosticar
from app.encuesta.puntuacion import preguntas_escala

CASO = yaml.safe_load((Path(__file__).parents[2] / "evals/casos/empresa_ficticia_01.yaml").read_text(encoding="utf-8"))

CONTEXTO = {
    "ctx_sector": "Otro",
    "ctx_tamano": "11-50",
    "ctx_rol": "Líder de área",
    "ctx_objetivo": "Decidir con datos",
    "ctx_dolores": [],
    "ctx_plazo": "Sin definir",
}


def _respuestas(valor: int, **por_dimension: int) -> dict:
    """Contexto válido + todas las escalas en `valor` (o el de su dimensión)."""
    escalas = {p["id"]: por_dimension.get(p["dimension"], valor) for p in preguntas_escala(metodologia.encuesta())}
    return {**CONTEXTO, **escalas}


def test_todo_en_1_es_indice_0_inicial():
    d = diagnosticar(_respuestas(1))
    assert (d["indice"], d["nivel"], d["nombre_nivel"]) == (0, 1, "Inicial")
    assert len(d["bloqueantes"]) == 3
    assert all(b["explicacion"] for b in d["bloqueantes"])


def test_todo_en_5_es_indice_100_optimizado():
    d = diagnosticar(_respuestas(5))
    assert (d["indice"], d["nivel"], d["nombre_nivel"]) == (100, 5, "Optimizado")


def test_caso_mixto():
    # estrategia = 5, las otras 7 dimensiones = 3 → (5 + 7×3) / 8 = 3.25 → round(2.25/4×100) = 56
    d = diagnosticar(_respuestas(3, estrategia=5))
    assert (d["indice"], d["nivel"], d["nombre_nivel"]) == (56, 3, "Definido")
    assert d["fortalezas"][0]["dimension"] == "estrategia"
    assert d["brechas"][-1]["dimension"] == "estrategia"


def test_empresa_ficticia_01():
    # A mano: est 2, pro 1.5, dat 1.5, tec 2, tal 2, cul 2.5, cli 2, ia (1+1+2)/3 = 1.33
    # suma 14.83 / 8 = 1.85 → round(0.85/4×100) = 21; nivel int(1.85) = 1 (Inicial)
    d = diagnosticar(CASO["encuesta"])
    assert d["indice_global"] == 1.85
    assert (d["indice"], d["nivel"], d["nombre_nivel"]) == (21, 1, "Inicial")
    # Fortalezas: cultura 2.5; empate en 2.0 lo gana estrategia por el orden de la rúbrica
    assert [f["dimension"] for f in d["fortalezas"]] == ["cultura", "estrategia"]
    assert d["brechas"][0]["dimension"] == "ia_gobierno"
    assert len(d["dimensiones"]) == 8
    assert [b["ruta"] for b in d["bloqueantes"]] == ["procesos", "datos", "tecnologia"]


def test_dimensiones_en_orden_de_la_rubrica():
    d = diagnosticar(_respuestas(2))
    assert [x["dimension"] for x in d["dimensiones"]] == list(metodologia.rubrica_madurez()["dimensiones"])


def test_dos_corridas_producen_el_mismo_json():
    r = CASO["encuesta"]
    assert json.dumps(diagnosticar(r), sort_keys=True) == json.dumps(diagnosticar(dict(r)), sort_keys=True)


def test_no_expone_la_recomendacion_de_plan():
    d = diagnosticar(CASO["encuesta"])
    assert "recomendacion_plan" not in d and "lead_score" not in d


@pytest.mark.parametrize("cambio, pregunta", [
    ({"ctx_sector": "Minería espacial"}, "ctx_sector"),
    ({"est_1": 7}, "est_1"),
    ({"ctx_plazo": None}, "ctx_plazo"),
])
def test_respuestas_invalidas_lanzan_error_por_pregunta(cambio, pregunta):
    with pytest.raises(ErrorValidacion) as e:
        diagnosticar({**_respuestas(3), **cambio})
    assert pregunta in e.value.errores


def test_falta_obligatoria():
    r = _respuestas(3)
    del r["ctx_rol"]
    with pytest.raises(ErrorValidacion) as e:
        diagnosticar(r)
    assert "ctx_rol" in e.value.errores


def test_versiones_registradas():
    v = diagnosticar(_respuestas(3))["versiones"]
    assert set(v) == {"encuesta", "rubrica", "rutas", "catalogo", "informe", "lead_score", "motor"}
    assert v["encuesta"]["version"] == metodologia.encuesta()["version"]
    assert v["informe"]["version"] == metodologia.informe()["version"]
    assert all(len(x["sha256"]) == 12 for k, x in v.items() if k != "motor")
    assert v["motor"] == versiones.MOTOR


def test_hash_ignora_fin_de_linea():
    assert versiones.huella("a: 1\r\nb: 2\r\n") == versiones.huella("a: 1\nb: 2\n")
    assert versiones.huella("a: 1\n") != versiones.huella("a: 2\n")


def test_informe_cubre_todas_las_rutas_y_niveles():
    informe = metodologia.informe()
    assert set(informe["bloqueantes"]) == set(metodologia.rutas()["rutas"])
    assert set(informe["hoja_ruta_30_60_90"]) == {1, 2, 3, 4, 5}
    for plan in informe["hoja_ruta_30_60_90"].values():
        assert set(plan) == {"dias_30", "dias_60", "dias_90"}
    assert len(informe["checklist_riesgos"]) == 4
