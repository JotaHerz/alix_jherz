"""El plan se elige DESPUÉS de la encuesta: recomendación y bloqueos previos."""
import json
from pathlib import Path

import pytest
import yaml

from app import metodologia
from app.agente.herramientas import Ejecutor
from app.encuesta.puntuacion import faltantes, validar
from app.ingesta import cuotas
from app.rutas.criticidad import desde_respuestas, plan_documental, recomendar_plan

ESCALA = [p["id"] for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "escala"]
CASO = yaml.safe_load((Path(__file__).parents[2] / "evals/casos/empresa_ficticia_01.yaml").read_text(encoding="utf-8"))


def _respuestas(valor: int, tamano: str = "11-50", dolor: str = "nada en particular") -> dict:
    return {**{pid: valor for pid in ESCALA}, "ctx_sector": "Comercio y distribución", "ctx_tamano": tamano,
            "ctx_rol": "Gerencia o dirección", "ctx_objetivo": "Reducir costos operativos",
            "ctx_dolores": [], "ctx_dolor": dolor, "ctx_plazo": "Sin definir"}


def test_empresa_madura_y_pequena_recibe_plan_esencial():
    rec = desde_respuestas(_respuestas(4))["recomendacion_plan"]
    assert rec["recomendado"] == "esencial"
    assert {o["plan"] for o in rec["opciones"]} == {"esencial", "profesional", "empresarial"}


def test_empresa_con_muchas_brechas_recibe_plan_mayor():
    rec = desde_respuestas(_respuestas(1))["recomendacion_plan"]
    assert rec["recomendado"] in ("profesional", "empresarial")
    esencial = next(o for o in rec["opciones"] if o["plan"] == "esencial")
    assert esencial["cobertura_pct"] < metodologia.reglas_recomendacion()["cobertura_minima_pct"]
    assert esencial["rutas_sin_cupo"]                     # explica qué quedaría sin documentos


def test_tamano_eleva_el_minimo():
    rec = desde_respuestas(_respuestas(4, tamano="Más de 1000"))["recomendacion_plan"]
    assert rec["recomendado"] == "empresarial"
    assert any("tamaño" in r for r in rec["razones"])


def test_cobertura_crece_con_el_plan():
    rec = desde_respuestas(CASO["encuesta"] | {"ctx_sector": "x", "ctx_tamano": "51-200"})["recomendacion_plan"]
    coberturas = [o["cobertura_pct"] for o in rec["opciones"]]
    assert coberturas == sorted(coberturas)
    assert rec["recomendado"] != "esencial"               # 51-200 personas → mínimo profesional


def test_rutas_no_dependen_del_plan():
    rutas = desde_respuestas(_respuestas(2))["rutas"]
    assert all(r["cupo_documentos"] == 0 for r in rutas)  # el cupo llega al elegir plan


def test_plan_documental_exige_plan_elegido():
    rutas = desde_respuestas(_respuestas(2))["rutas"]
    with pytest.raises(ValueError, match="después de elegir el plan"):
        plan_documental(rutas, metodologia.politica_carga())
    assert len(plan_documental(rutas, metodologia.politica_carga("esencial"))) <= 8


def test_sin_plan_no_se_carga_nada(tmp_path):
    archivo = tmp_path / "a.pdf"
    archivo.write_bytes(b"%PDF")
    with pytest.raises(cuotas.CargaRechazada):
        cuotas.validar(archivo, cuotas.EstadoCupo(0, 0, set()), True, politica=metodologia.politica_carga())


class RepoSinPlan:
    org = "org-1"

    def __init__(self, respuestas):
        self._r = respuestas

    def organizacion(self):
        return {"fase_actual": 1, "plan": None}

    def respuestas(self):
        return self._r


def test_alix_ve_la_recomendacion_antes_del_plan():
    ej = Ejecutor(RepoSinPlan(_respuestas(2)), buscar=None, listar_docs=None)
    out = json.loads(ej.ejecutar("ver_rutas", {}))
    assert out["plan"] == "pendiente" and "recomendacion_plan" in out and "no pidas documentos" in out["aviso"]
    incompleta = Ejecutor(RepoSinPlan({"est_1": 3}), buscar=None, listar_docs=None)
    assert "no está completa" in json.loads(incompleta.ejecutar("ver_rutas", {}))["aviso"]


# --- Dimensión IA y gobierno de datos (spec 001, D1) ----------------------------------
def _preguntas(enc: dict) -> dict[str, dict]:
    return {p["id"]: p for s in enc["secciones"] for p in s["preguntas"]}


def test_encuesta_v3_contexto_cerrado():
    enc = metodologia.encuesta()
    preguntas = _preguntas(enc)
    escala = [p for p in preguntas.values() if p["tipo"] == "escala"]
    ia = [p for p in escala if p["dimension"] == "ia_gobierno"]
    assert enc["version"] == 3 and len(preguntas) == 24 and len(escala) == 17 and len(ia) == 3
    assert list(preguntas)[:3] == ["ctx_sector", "ctx_tamano", "ctx_rol"]          # REQ-2.1
    assert "Otro" in preguntas["ctx_sector"]["opciones"]
    for pid in ("ctx_sector", "ctx_tamano", "ctx_rol", "ctx_objetivo", "ctx_plazo"):
        assert preguntas[pid]["tipo"] == "seleccion" and preguntas[pid].get("obligatoria", True)
    dolores = preguntas["ctx_dolores"]
    assert dolores["tipo"] == "multiple" and dolores["min"] == 0 and dolores["max"] == 3     # REQ-2.4
    libre = preguntas["ctx_dolor"]
    assert libre["tipo"] == "texto" and libre["obligatoria"] is False and libre["max_caracteres"] == 280
    assert "ia_gobierno" in metodologia.rubrica_madurez()["dimensiones"]
    assert "ia_gobierno" in metodologia.rutas()["rutas"]


def test_rutas_por_opcion_son_validas():
    rutas = set(metodologia.rutas()["rutas"])
    preguntas = _preguntas(metodologia.encuesta())
    for pid in ("ctx_objetivo", "ctx_dolores"):
        p = preguntas[pid]
        assert set(p["rutas_por_opcion"]) == set(p["opciones"]), pid    # toda opción declara rutas
        for opcion, declaradas in p["rutas_por_opcion"].items():
            assert declaradas and set(declaradas) <= rutas, (pid, opcion)
    for p in preguntas.values():
        if p["tipo"] != "escala":
            assert all(isinstance(o, str) for o in p.get("opciones", [])), p["id"]


def test_caso_de_evaluacion_usa_opciones_de_la_encuesta():
    preguntas = _preguntas(metodologia.encuesta())
    for pid, valor in CASO["encuesta"].items():
        tipo = preguntas[pid]["tipo"]
        if tipo == "seleccion":
            assert valor in preguntas[pid]["opciones"], pid
        elif tipo == "multiple":
            assert set(valor) <= set(preguntas[pid]["opciones"]), pid


def test_ia_gobierno_baja_es_ruta_critica():
    respuestas = {**_respuestas(4), "ia_1": 1, "ia_2": 1, "ia_3": 2}
    rutas = {r["ruta"]: r for r in desde_respuestas(respuestas)["rutas"]}
    assert rutas["ia_gobierno"]["nivel"] == "critica"
    assert rutas["ia_gobierno"]["orden"] == 1


@pytest.mark.parametrize("dolor, relevante", [
    ("La historia clínica se diligencia a mano a diario", False),   # "ia" dentro de palabras
    ("Usamos ChatGPT sin reglas y con datos de clientes", True),
    ("No sabemos si cumplimos la ley 1581 de datos personales", True),
])
def test_relevancia_ia_gobierno_por_palabras_clave(dolor, relevante):
    rutas = {r["ruta"]: r for r in desde_respuestas(_respuestas(3, dolor=dolor))["rutas"]}
    assert rutas["ia_gobierno"]["relevante"] is relevante


# --- T02: tipos seleccion/multiple, obligatoria y relevancia por mapeo ----------------------
def _relevantes(respuestas: dict) -> set[str]:
    return {r["ruta"] for r in desde_respuestas(respuestas)["rutas"] if r["relevante"]}


def test_respuestas_cerradas_no_activan_palabras_clave():
    # Rol "Gerencia o dirección" ya no activa estrategia por "dirección".
    # Calculado a mano: objetivo → procesos, tecnologia; dolores → procesos, cliente;
    # texto libre → procesos (pedido), cliente (whatsapp), datos (excel).
    assert _relevantes(CASO["encuesta"]) == {"procesos", "tecnologia", "cliente", "datos"}


def test_sector_servicios_no_activa_cliente():
    resp = _respuestas(3) | {"ctx_sector": "Servicios profesionales"}
    assert "cliente" not in _relevantes(resp)


def test_dolores_multiples_elevan_todas_sus_rutas():
    resp = _respuestas(3) | {"ctx_dolores": ["Reportes e indicadores", "Talento humano y nómina"]}
    assert _relevantes(resp) == {"procesos", "tecnologia", "datos", "talento"}


def test_sin_dolores_ni_texto_solo_cuenta_el_objetivo():
    resp = _respuestas(3) | {"ctx_objetivo": "Decidir con datos", "ctx_dolor": ""}
    assert _relevantes(resp) == {"datos"}


def test_multiple_admite_un_valor_suelto():
    resp = _respuestas(3) | {"ctx_dolores": "Atención al cliente"}
    assert "cliente" in _relevantes(resp)


def test_texto_opcional_no_falta_y_obligatorias_si():
    completas = {k: v for k, v in _respuestas(3).items() if k != "ctx_dolor"}
    assert faltantes(completas) == []
    assert faltantes(completas | {"ctx_rol": ""}) == ["ctx_rol"]
    sin_dolores = {k: v for k, v in completas.items() if k != "ctx_dolores"}
    assert faltantes(sin_dolores) == ["ctx_dolores"]          # hay que responderla, aunque sea con []


@pytest.mark.parametrize("cambio, pregunta", [
    ({"ctx_sector": "Minería"}, "ctx_sector"),
    ({"ctx_dolores": ["Atención al cliente", "Pedidos y ventas", "Facturación y cartera", "Gestión documental"]}, "ctx_dolores"),
    ({"ctx_dolores": ["No existe"]}, "ctx_dolores"),
    ({"ctx_dolor": "x" * 281}, "ctx_dolor"),
    ({"est_1": 6}, "est_1"),
    ({"pregunta_rara": 1}, "pregunta_rara"),
])
def test_validar_rechaza_respuestas_invalidas(cambio, pregunta):
    errores = validar(_respuestas(3) | cambio)
    assert list(errores) == [pregunta]


def test_validar_acepta_respuestas_correctas():
    assert validar(_respuestas(3)) == {}
    assert validar(CASO["encuesta"]) == {}
