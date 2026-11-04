"""T02: tipos de pregunta, obligatoria/publica, relevancia por mapeo y respuestas múltiples.

La encuesta es sintética porque el YAML v3 llega en T01b. OPCIONES_RUTAS es la tabla
aprobada en plan §4 (decisión P2).
"""
import copy
import json
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from app import metodologia
from app.agente.herramientas import Ejecutor
from app.db import repositorio
from app.encuesta.puntuacion import (encuesta_publica, faltantes, leer_respuesta, preguntas_escala, puntuar,
                                     serializar_respuesta)
from app.rutas.criticidad import calcular_rutas, desde_respuestas

OPCIONES_RUTAS = {
    "ctx_objetivo": {
        "reducir_costos": ["procesos"],
        "crecer_ventas": ["cliente", "estrategia"],
        "experiencia_cliente": ["cliente"],
        "decidir_datos": ["datos"],
        "cumplimiento_riesgos": ["ia_gobierno", "procesos"],
    },
    "ctx_dolores": {
        "atencion_cliente": ["cliente"],
        "pedidos_ventas": ["procesos", "cliente"],
        "facturacion_cartera": ["procesos"],
        "reportes": ["datos"],
        "documental": ["procesos"],
        "inventario_compras": ["datos", "procesos"],
        "talento_nomina": ["talento", "procesos"],
        "agendamiento": ["cliente", "procesos"],
    },
}
CASOS_OPCIONES = [(pregunta, opcion, rutas) for pregunta, opciones in OPCIONES_RUTAS.items()
                  for opcion, rutas in opciones.items()]
ESCALA = preguntas_escala(metodologia.encuesta())


def _opciones(pregunta: str) -> list[dict]:
    return [{"id": i, "etiqueta": i, "rutas": r} for i, r in OPCIONES_RUTAS[pregunta].items()]


def _encuesta() -> dict:
    return {"version": 99, "secciones": [
        {"titulo": "Contexto", "preguntas": [
            {"id": "ctx_sector", "tipo": "seleccion", "texto": "s",
             "opciones": [{"id": "manufactura", "etiqueta": "Manufactura"}, {"id": "otro", "etiqueta": "Otro"}]},
            {"id": "ctx_tamano", "tipo": "seleccion", "texto": "t", "opciones": [{"id": "11-50", "etiqueta": "11-50"}]},
            {"id": "ctx_objetivo", "tipo": "seleccion", "texto": "o", "opciones": _opciones("ctx_objetivo")},
            {"id": "ctx_dolores", "tipo": "multiple", "obligatoria": False, "texto": "d",
             "opciones": _opciones("ctx_dolores")},
            {"id": "ctx_dolor", "tipo": "texto", "obligatoria": False, "publica": False, "texto": "l"},
        ]},
        {"titulo": "Madurez", "preguntas": copy.deepcopy(ESCALA)},
    ]}


ENCUESTA = _encuesta()
ESCALA_EN_3 = {p["id"]: 3 for p in ESCALA}
COMPLETA = {**ESCALA_EN_3, "ctx_sector": "otro", "ctx_tamano": "11-50", "ctx_objetivo": "reducir_costos"}


def _rutas(contexto: dict, encuesta: dict | None = None) -> dict[str, dict]:
    encuesta = encuesta or ENCUESTA
    return {r["ruta"]: r for r in calcular_rutas(puntuar(ESCALA_EN_3, encuesta), contexto, encuesta=encuesta)}


def _relevantes(contexto: dict, encuesta: dict | None = None) -> set[str]:
    return {r for r, datos in _rutas(contexto, encuesta).items() if datos["relevante"]}


# --- Relevancia por mapeo (REQ-2.10) ---------------------------------------------------
@pytest.mark.parametrize("pregunta, opcion, esperadas", CASOS_OPCIONES)
def test_cada_opcion_eleva_exactamente_sus_rutas(pregunta, opcion, esperadas):
    valor = [opcion] if pregunta == "ctx_dolores" else opcion
    rutas = _rutas({pregunta: valor})
    assert {r for r, d in rutas.items() if d["relevante"]} == set(esperadas)
    assert {r: d["criticidad"] for r, d in rutas.items()} == {
        r: 75 if r in esperadas else 50 for r in rutas}


def test_varias_opciones_suman_sus_rutas():
    contexto = {"ctx_objetivo": "decidir_datos", "ctx_dolores": ["talento_nomina", "atencion_cliente"]}
    assert _relevantes(contexto) == {"datos", "talento", "procesos", "cliente"}


def test_sin_dolores_seleccionados_no_hay_relevancia():
    assert _relevantes({"ctx_dolores": []}) == set()


def test_opcion_inexistente_no_influye():
    assert _relevantes({"ctx_objetivo": "no_existe", "ctx_dolores": ["tampoco"]}) == set()


@pytest.mark.parametrize("pregunta, valor", [
    ("ctx_sector", "manufactura"), ("ctx_sector", "Manufactura"),
    ("ctx_sector", "servicios_profesionales"), ("ctx_sector", "Servicios profesionales"),
    ("ctx_tamano", "21-250"),
    ("ctx_rol", "gerencia"), ("ctx_rol", "Gerencia o dirección"), ("ctx_rol", "Operaciones"),
    ("ctx_plazo", "0_3"), ("ctx_plazo", "Sin definir"),
])
def test_sector_tamano_rol_y_plazo_no_alteran_ninguna_ruta(pregunta, valor):
    assert _rutas({pregunta: valor}) == _rutas({})


def test_manufactura_no_activa_procesos_con_la_encuesta_real():
    puntuacion = puntuar(ESCALA_EN_3)
    assert not any(r["relevante"] for r in calcular_rutas(puntuacion, {"ctx_sector": "Manufactura"}))


def test_rutas_declaradas_en_otra_pregunta_no_influyen():
    encuesta = _encuesta()
    encuesta["secciones"][0]["preguntas"][0]["opciones"][0]["rutas"] = ["procesos"]
    assert _relevantes({"ctx_sector": "manufactura"}, encuesta) == set()


def test_palabras_clave_solo_en_ctx_dolor():
    assert "procesos" in _relevantes({"ctx_dolor": "Los pedidos se pierden"})
    assert _relevantes({"ctx_objetivo": "Los pedidos se pierden"}) == set()
    assert _relevantes({"ctx_sector": "Los pedidos se pierden"}) == set()


# --- obligatoria y faltantes (REQ-2.6) --------------------------------------------------
def test_faltantes_ignora_opcionales():
    assert faltantes(COMPLETA, ENCUESTA) == []


def test_faltantes_exige_obligatorias_por_defecto():
    respuestas = {k: v for k, v in COMPLETA.items() if k != "ctx_sector"}
    assert faltantes(respuestas, ENCUESTA) == ["ctx_sector"]


def test_multiple_obligatoria_vacia_cuenta_como_faltante():
    encuesta = _encuesta()
    encuesta["secciones"][0]["preguntas"][3]["obligatoria"] = True
    assert faltantes({**COMPLETA, "ctx_dolores": []}, encuesta) == ["ctx_dolores"]
    assert faltantes({**COMPLETA, "ctx_dolores": ["reportes"]}, encuesta) == []


def test_multiple_opcional_vacia_no_falta():
    assert faltantes({**COMPLETA, "ctx_dolores": []}, ENCUESTA) == []


# --- completa ---------------------------------------------------------------------------
def _respuestas_reales() -> dict:
    return {p["id"]: 3 if p["tipo"] == "escala" else "x"
            for s in metodologia.encuesta()["secciones"] for p in s["preguntas"]}


def test_completa_es_verdadero_desde_respuestas():
    assert desde_respuestas(_respuestas_reales())["puntuacion"]["completa"] is True


def test_completa_es_falso_si_falta_una_obligatoria():
    respuestas = _respuestas_reales()
    del respuestas["ctx_sector"]
    assert desde_respuestas(respuestas)["puntuacion"]["completa"] is False


class RepoSinPlan:
    org = "org-1"

    def organizacion(self):
        return {"fase_actual": 1, "plan": None}

    def respuestas(self):
        return _respuestas_reales()


def test_alix_ve_la_encuesta_completa():
    ejecutor = Ejecutor(RepoSinPlan(), buscar=None, listar_docs=None)
    assert json.loads(ejecutor.ejecutar("ver_madurez", {}))["completa"] is True


# --- Vista pública (REQ-2.9) ------------------------------------------------------------
def test_encuesta_publica_excluye_no_publicas_y_campos_internos():
    publica = encuesta_publica(ENCUESTA)
    preguntas = {p["id"]: p for s in publica["secciones"] for p in s["preguntas"]}
    assert "ctx_dolor" not in preguntas and "ctx_dolores" in preguntas
    assert len(preguntas) == len(ESCALA) + 4
    assert "rutas" not in json.dumps(publica) and "publica" not in json.dumps(publica)
    assert preguntas["ctx_dolores"]["opciones"][0] == {"id": "atencion_cliente", "etiqueta": "atencion_cliente"}
    assert preguntas["ctx_dolores"]["obligatoria"] is False


def test_encuesta_publica_omite_secciones_sin_preguntas():
    encuesta = {"version": 1, "secciones": [
        {"titulo": "Interna", "preguntas": [{"id": "a", "tipo": "texto", "publica": False}]}]}
    assert encuesta_publica(encuesta)["secciones"] == []


def test_encuesta_publica_no_modifica_la_original():
    original = _encuesta()
    encuesta_publica(original)
    assert original == _encuesta()


# --- Respuestas múltiples como JSON (ida y vuelta) --------------------------------------
@pytest.mark.parametrize("pregunta, valor, texto, leido", [
    ("ctx_dolores", ["reportes", "documental"], '["reportes", "documental"]', ["reportes", "documental"]),
    ("ctx_dolores", [], "[]", []),
    ("ctx_dolor", '["esto es texto libre"]', '["esto es texto libre"]', '["esto es texto libre"]'),
    ("ctx_sector", "otro", "otro", "otro"),
    ("est_1", 3, "3", "3"),
])
def test_ida_y_vuelta(pregunta, valor, texto, leido):
    assert serializar_respuesta(valor) == texto
    assert leer_respuesta(pregunta, texto, ENCUESTA) == leido


class _Cursor:
    def __init__(self, filas):
        self._filas = filas

    def fetchall(self):
        return self._filas


class _ConexionFalsa:
    """Guarda lo que llegaría a `respuestas_encuesta.valor`, que es de tipo text."""

    def __init__(self):
        self.tabla = {}

    def execute(self, sql, args):
        if sql.startswith("INSERT"):
            assert isinstance(args[2], str)
            self.tabla[args[1]] = args[2]
            return _Cursor([])
        return _Cursor([{"pregunta_id": k, "valor": v} for k, v in self.tabla.items()])


def test_repositorio_devuelve_la_lista_guardada(monkeypatch):
    falsa = _ConexionFalsa()

    @contextmanager
    def conexion():
        yield falsa

    monkeypatch.setattr(repositorio, "conexion", conexion)
    monkeypatch.setattr(metodologia, "encuesta", lambda: ENCUESTA)
    repo = repositorio.Repositorio("org-1")
    repo.guardar_respuestas({"ctx_dolores": ["reportes", "agendamiento"], "ctx_dolor": "texto", "est_1": 4}, "ana")

    assert falsa.tabla["ctx_dolores"] == '["reportes", "agendamiento"]'
    assert repo.respuestas() == {"ctx_dolores": ["reportes", "agendamiento"], "ctx_dolor": "texto", "est_1": "4"}


# --- API de la consola ------------------------------------------------------------------
class RepoEnMemoria:
    def __init__(self, organizacion_id):
        self.guardadas = {}

    def guardar_respuestas(self, respuestas, respondido_por):
        self.guardadas.update(respuestas)

    def respuestas(self):
        return self.guardadas

    def organizacion(self):
        return {"plan": None}

    def guardar_rutas(self, rutas, solicitudes):
        pass

    def registros(self, tipo):
        return []

    def registrar(self, *args):
        return "id-1"


def test_api_acepta_respuestas_multiples_y_reporta_completa(monkeypatch):
    from app import main
    from app.api import consola

    monkeypatch.setattr(consola, "Repositorio", RepoEnMemoria)
    monkeypatch.setattr(metodologia, "encuesta", lambda: ENCUESTA)
    cuerpo = {"respuestas": {**COMPLETA, "ctx_dolores": ["talento_nomina"]}}
    respuesta = TestClient(main.crear_app(habilitar_consola=True)).post("/organizaciones/org-1/encuesta", json=cuerpo)

    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["completa"] is True and datos["pendientes"] == []
    assert {r["ruta"] for r in datos["rutas"] if r["relevante"]} == {"procesos", "talento"}
