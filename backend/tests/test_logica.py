"""Pruebas de la lógica de negocio de ALIX (sin base de datos ni API)."""
import json

import pytest

from app import metodologia
from app.agente import estado as maquina
from app.agente.herramientas import ESQUEMAS, Ejecutor
from app.encuesta.puntuacion import faltantes, puntuar
from app.ingesta.fragmentacion import fragmentar
from app.medicion.kpis import avance_hacia_meta, resumen_valor
from app.portafolio.priorizacion import priorizar, puntaje


# --- Metodología --------------------------------------------------------------
def test_metodologia_tiene_cinco_fases_con_guia():
    fases = metodologia.fases()
    assert [f["id"] for f in fases] == [1, 2, 3, 4, 5]
    assert "Fase 3" in metodologia.texto_completo()


def test_encuesta_cubre_todas_las_dimensiones():
    dims_rubrica = set(metodologia.rubrica_madurez()["dimensiones"])
    dims_encuesta = {p["dimension"] for s in metodologia.encuesta()["secciones"]
                     for p in s["preguntas"] if p["tipo"] == "escala"}
    assert dims_encuesta == dims_rubrica


# --- Encuesta -----------------------------------------------------------------
def test_puntuacion_por_dimension_y_global():
    resp = {p["id"]: 3 for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "escala"}
    resp["dat_1"], resp["dat_2"] = 1, 2
    r = puntuar(resp)
    datos = next(d for d in r["dimensiones"] if d["dimension"] == "datos")
    assert datos["puntaje"] == 1.5 and datos["nivel"] == 1
    assert r["dimensiones"][0]["dimension"] == "datos"          # la más débil primero
    assert 2 < r["indice_global"] < 3


def test_respuesta_fuera_de_escala_falla():
    with pytest.raises(ValueError):
        puntuar({"est_1": 7})


def test_faltantes_incluye_contexto():
    assert "ctx_sector" in faltantes({"est_1": 3})


# --- Fases --------------------------------------------------------------------
def test_fase_1_requiere_hallazgos_y_objetivo():
    est = maquina.evaluar(1, {"hallazgo": 2})
    assert est.faltantes == {"hallazgo": 3, "objetivo_negocio": 1}
    assert not maquina.puede_avanzar(est)[0]


def test_fase_completa_necesita_aprobacion():
    est = maquina.evaluar(1, {"hallazgo": 5, "objetivo_negocio": 1})
    assert est.lista_para_cierre
    assert not maquina.puede_avanzar(est)[0]
    assert maquina.puede_avanzar(maquina.evaluar(1, est.conteos, aprobada=True))[0]
    assert maquina.siguiente_fase(1) == 2 and maquina.siguiente_fase(5) is None


# --- Priorización -------------------------------------------------------------
def test_priorizacion_ordena_victorias_rapidas_primero():
    inis = [
        {"id": "a", "titulo": "ERP nuevo", "valor": 5, "esfuerzo": 5, "adopcion": 2, "riesgo": 4},
        {"id": "b", "titulo": "Automatizar facturas", "valor": 4, "esfuerzo": 2, "adopcion": 4, "riesgo": 2},
        {"id": "c", "titulo": "Chat interno", "valor": 1, "esfuerzo": 5, "adopcion": 2, "riesgo": 3},
    ]
    p = priorizar(inis)
    assert [i["id"] for i in p] == ["b", "a", "c"]
    assert p[0]["cuadrante"] == "victoria_rapida" and p[0]["ola"] == 1
    assert p[-1]["ola"] is None


def test_puntaje_extremos():
    assert puntaje({"valor": 5, "adopcion": 5, "esfuerzo": 1, "riesgo": 1}) == 100.0
    assert puntaje({"valor": 1, "adopcion": 1, "esfuerzo": 5, "riesgo": 5}) == 0.0


# --- Medición -----------------------------------------------------------------
def test_avance_kpi_que_sube_y_que_baja():
    assert avance_hacia_meta(10, 20, 15) == 50.0
    assert avance_hacia_meta(40, 10, 25) == 50.0           # horas que deben bajar


def test_resumen_valor():
    r = resumen_valor([
        {"nombre": "Horas facturación", "linea_base": 40, "meta": 10, "actual": 8},
        {"nombre": "NPS", "linea_base": 20, "meta": 50, "actual": None},
    ])
    assert r["metas_cumplidas"] == 1 and r["kpis"][1]["estado"] == "sin_medicion"


# --- Fragmentación ------------------------------------------------------------
def test_fragmentar_respeta_limite():
    texto = "\n\n".join(f"Párrafo {i} " + "x" * 300 for i in range(20))
    partes = fragmentar(texto, max_chars=1000, solape=100)
    assert len(partes) > 1 and all(len(p) <= 1000 + 102 for p in partes)
    assert fragmentar("") == []


# --- Herramientas -------------------------------------------------------------
def test_esquemas_unicos_y_con_implementacion():
    nombres = [e["name"] for e in ESQUEMAS]
    assert len(nombres) == len(set(nombres))
    assert all(hasattr(Ejecutor, f"h_{n}") for n in nombres)


class RepoFalso:
    org = "org-1"

    def __init__(self):
        self.guardados = []

    def organizacion(self):
        return {"fase_actual": 1, "nombre": "Demo"}

    def conteos_fase(self, fase):
        return {"hallazgo": len(self.guardados)}

    def fase_aprobada(self, fase):
        return False

    def requerimientos_abiertos(self):
        return []

    def registrar(self, fase, tipo, titulo, contenido, fuente):
        self.guardados.append((fase, tipo, fuente))
        return "id-1"


def test_ejecutor_registra_con_fuente_y_reporta_errores():
    repo = RepoFalso()
    ej = Ejecutor(repo, buscar=lambda *a: [], listar_docs=lambda *a: [])
    out = json.loads(ej.ejecutar("registrar_entregable", {
        "tipo": "hallazgo", "titulo": "Facturación manual", "contenido": {}, "fuente": "informe.pdf · pág. 3"}))
    assert out["id"] == "id-1" and repo.guardados == [(1, "hallazgo", "informe.pdf · pág. 3")]
    assert "faltantes" in json.loads(ej.ejecutar("ver_estado", {}))
    assert "error" in json.loads(ej.ejecutar("no_existe", {}))
    assert json.loads(ej.ejecutar("solicitar_cierre_fase", {"resumen": "x"}))["ok"] is False
