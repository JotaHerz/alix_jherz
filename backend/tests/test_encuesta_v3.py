"""T01b: la encuesta real v3 cumple el plan §4 y comparte ids con el catálogo y las políticas."""
import json

import pytest
import yaml

from app import metodologia
from app.config import DIR_METODOLOGIA
from app.encuesta.puntuacion import encuesta_publica, faltantes, puntuar
from app.rutas.criticidad import calcular_rutas
from test_encuesta_tipos import CASOS_OPCIONES, OPCIONES_RUTAS

ENCUESTA = metodologia.encuesta()
PREGUNTAS = {p["id"]: p for s in ENCUESTA["secciones"] for p in s["preguntas"]}
CATALOGO = yaml.safe_load((DIR_METODOLOGIA / "catalogo" / "casos_uso.yaml").read_text(encoding="utf-8"))
ESCALA_EN_3 = {i: 3 for i, p in PREGUNTAS.items() if p["tipo"] == "escala"}
CONTEXTO = ["ctx_sector", "ctx_tamano", "ctx_rol", "ctx_objetivo", "ctx_dolores", "ctx_dolor", "ctx_plazo"]


def _ids(pregunta: str) -> list[str]:
    return [o["id"] for o in PREGUNTAS[pregunta]["opciones"]]


# --- Forma de la encuesta (REQ-2.1, 2.2) ------------------------------------------------
def test_es_la_version_4():
    assert ENCUESTA["version"] == 4


def test_24_preguntas_7_de_contexto_y_17_de_escala():
    assert len(PREGUNTAS) == 24
    assert len(ESCALA_EN_3) == 17
    assert [i for i in PREGUNTAS if i.startswith("ctx_")] == CONTEXTO


def test_23_preguntas_publicas():
    publicas = [p["id"] for s in encuesta_publica(ENCUESTA)["secciones"] for p in s["preguntas"]]
    assert len(publicas) == 23 and "ctx_dolor" not in publicas


def test_primero_sector_tamano_y_rol():
    assert CONTEXTO[:3] == list(PREGUNTAS)[:3]


def test_vista_publica_sin_campos_internos():
    assert '"rutas"' not in json.dumps(encuesta_publica(ENCUESTA))


# --- Tipos y opcionales (REQ-2.4) -------------------------------------------------------
@pytest.mark.parametrize("pregunta, tipo", [
    ("ctx_sector", "seleccion"), ("ctx_tamano", "seleccion"), ("ctx_rol", "seleccion"),
    ("ctx_objetivo", "seleccion"), ("ctx_plazo", "seleccion"), ("ctx_dolores", "multiple"), ("ctx_dolor", "texto"),
])
def test_tipos_de_contexto(pregunta, tipo):
    assert PREGUNTAS[pregunta]["tipo"] == tipo


def test_ctx_dolores_es_opcional_con_maximo_3():
    assert PREGUNTAS["ctx_dolores"]["obligatoria"] is False
    assert PREGUNTAS["ctx_dolores"]["max_opciones"] == 3


def test_ctx_dolor_es_opcional_no_publica_y_acotada():
    dolor = PREGUNTAS["ctx_dolor"]
    assert dolor["obligatoria"] is False and dolor["publica"] is False and dolor["max_caracteres"] == 280


def test_sin_las_opcionales_la_encuesta_esta_completa():
    respuestas = {**ESCALA_EN_3, "ctx_sector": "otro", "ctx_tamano": "21-250", "ctx_rol": "otro",
                  "ctx_objetivo": "reducir_costos", "ctx_plazo": "sin_definir"}
    assert faltantes(respuestas) == []
    assert puntuar(respuestas)["completa"] is True


@pytest.mark.parametrize("pregunta", ["ctx_sector", "ctx_tamano", "ctx_rol", "ctx_objetivo", "ctx_dolores", "ctx_plazo"])
def test_opciones_con_id_unico_y_etiqueta(pregunta):
    opciones = PREGUNTAS[pregunta]["opciones"]
    assert all(isinstance(o, dict) and o["id"] and o["etiqueta"] for o in opciones)
    assert len(_ids(pregunta)) == len(set(_ids(pregunta)))


# --- Mapeo aprobado (P2) ----------------------------------------------------------------
@pytest.mark.parametrize("pregunta", ["ctx_objetivo", "ctx_dolores"])
def test_mapeo_coincide_con_el_plan(pregunta):
    assert {o["id"]: o["rutas"] for o in PREGUNTAS[pregunta]["opciones"]} == OPCIONES_RUTAS[pregunta]


@pytest.mark.parametrize("pregunta", ["ctx_sector", "ctx_tamano", "ctx_rol", "ctx_plazo"])
def test_las_demas_preguntas_no_declaran_rutas(pregunta):
    assert not any("rutas" in o for o in PREGUNTAS[pregunta]["opciones"])


def test_todas_las_rutas_existen():
    existentes = set(metodologia.rutas()["rutas"])
    assert {r for pregunta in OPCIONES_RUTAS for o in PREGUNTAS[pregunta]["opciones"] for r in o["rutas"]} <= existentes


@pytest.mark.parametrize("pregunta, opcion, esperadas", CASOS_OPCIONES)
def test_la_encuesta_real_eleva_exactamente_esas_rutas(pregunta, opcion, esperadas):
    valor = [opcion] if pregunta == "ctx_dolores" else opcion
    rutas = calcular_rutas(puntuar(ESCALA_EN_3), {pregunta: valor})
    assert {r["ruta"] for r in rutas if r["relevante"]} == set(esperadas)


# --- Ids compartidos ----------------------------------------------------------------------
def test_sectores_del_catalogo_existen_en_la_encuesta():
    sectores = {s for caso in CATALOGO["casos"] for s in caso["sectores"]} - {"transversal"}
    assert sectores <= set(_ids("ctx_sector"))


def test_dolores_del_catalogo_coinciden_con_la_encuesta():
    assert {d for caso in CATALOGO["casos"] for d in caso["dolores"]} == set(_ids("ctx_dolores"))


def test_tamanos_coinciden_con_catalogo_y_politica():
    tamanos = set(_ids("ctx_tamano"))
    assert tamanos == set(CATALOGO["costo_hora_cop"])
    assert tamanos == set(metodologia.reglas_recomendacion()["minimo_por_tamano"])
    assert all(set(c["ahorro"]["horas_tarea_mes"]) == tamanos for c in CATALOGO["casos"])
