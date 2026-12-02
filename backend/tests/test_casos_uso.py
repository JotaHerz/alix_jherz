"""Casos de uso, matriz y valor del diagnóstico público (spec 001, T04)."""
import copy
from pathlib import Path

import pytest
import yaml

from app import metodologia
from app.diagnostico.casos_uso import seleccionar_casos, validar_catalogo
from app.diagnostico.motor import diagnosticar
from app.diagnostico.valor import estimar
from app.encuesta.puntuacion import preguntas_escala

CASO = yaml.safe_load((Path(__file__).parents[2] / "evals/casos/empresa_ficticia_01.yaml").read_text(encoding="utf-8"))
CONTEXTO = {"ctx_sector": "Otro", "ctx_tamano": "11-50", "ctx_rol": "Líder de área",
            "ctx_objetivo": "Decidir con datos", "ctx_dolores": [], "ctx_plazo": "Sin definir"}


def _respuestas(valor: int, **contexto) -> dict:
    escalas = {p["id"]: valor for p in preguntas_escala(metodologia.encuesta())}
    return {**CONTEXTO, **contexto, **escalas}


def _ids(d: dict) -> list[str]:
    return [c["id"] for c in d["casos_uso"]]


# --- Catálogo -------------------------------------------------------------------------
def test_catalogo_valido():
    assert validar_catalogo(metodologia.catalogo_casos()) == []


@pytest.mark.parametrize("campo, valor, fragmento", [
    ("esfuerzo", 7, "esfuerzo"),
    ("sectores", ["Minería espacial"], "sector"),
    ("dolores", ["Pedidos"], "dolor"),
    ("rutas", ["marketing"], "ruta"),
    ("tipo", "magia", "tipo"),
    ("nivel_min", 4, "nivel"),               # nivel_min 4 > nivel_max 3
])
def test_validador_detecta_campos_invalidos(campo, valor, fragmento):
    cat = copy.deepcopy(metodologia.catalogo_casos())
    cat["casos"][0][campo] = valor           # cap_pedidos_estructurada (nivel_max 3)
    errores = validar_catalogo(cat)
    assert any(fragmento in e and "cap_pedidos_estructurada" in e for e in errores), errores


def test_validador_detecta_ahorro_y_costo_incompletos():
    cat = copy.deepcopy(metodologia.catalogo_casos())
    cat["casos"][0]["ahorro"]["porcentaje"] = 1.5
    del cat["casos"][1]["ahorro"]["horas_tarea_mes"]["1-10"]
    del cat["costo_hora_cop"]["Más de 1000"]
    cat["casos"].append(copy.deepcopy(cat["casos"][2]))      # id repetido
    errores = " | ".join(validar_catalogo(cat))
    for fragmento in ("porcentaje", "horas_tarea_mes", "costo_hora_cop", "repetido"):
        assert fragmento in errores


# --- Selección ------------------------------------------------------------------------
def test_todo_en_1_solo_habilitacion_sin_ia():
    d = diagnosticar(_respuestas(1))
    assert 3 <= len(d["casos_uso"]) <= 5
    assert {"mapa_procesos_criticos", "fuente_unica_datos"} <= set(_ids(d))
    assert all(c["tipo"] != "ia" for c in d["casos_uso"])


def test_todo_en_5_escalamiento():
    d = diagnosticar(_respuestas(5))
    escalamiento = set(metodologia.catalogo_casos()["tipos_escalamiento"])
    assert len(d["casos_uso"]) >= 3
    assert all(c["tipo"] in escalamiento for c in d["casos_uso"])


def test_sector_otro_solo_transversales():
    d = diagnosticar(_respuestas(3))
    por_id = {c["id"]: c for c in metodologia.catalogo_casos()["casos"]}
    assert all(por_id[i]["sectores"] == ["transversal"] for i in _ids(d))


def test_sector_elegido_trae_sus_casos():
    d = diagnosticar(_respuestas(3, ctx_sector="Salud", ctx_dolores=["Agendamiento y citas"]))
    assert _ids(d)[0] == "agendamiento_en_linea"


def test_sin_dolores_igual_entrega_casos():
    d = diagnosticar(_respuestas(2))
    assert 3 <= len(d["casos_uso"]) <= 5
    assert all(c["afinidad"] >= 0 for c in d["casos_uso"])


def test_empresa_ficticia_01():
    # Nivel 1, Comercio, dolor "Pedidos y ventas"; rutas críticas: todas menos cultura (alta).
    # cap_pedidos: 3 (dolor) + 3 (procesos crítica) = 6; el resto de candidatos tiene 3 y desempata
    # por esfuerzo asc (politica_uso_ia: 1), valor desc e id asc. fuente_unica_datos (esfuerzo 3) queda 6.º.
    d = diagnosticar(CASO["encuesta"])
    assert _ids(d) == ["cap_pedidos_estructurada", "politica_uso_ia", "alfabetizacion_ia_equipo",
                       "mapa_procesos_criticos", "nomina_novedades"]
    assert d["casos_uso"][0]["afinidad"] == 6
    assert d["casos_uso"][0]["cuadrante"] == "victoria_rapida"


def _catalogo_desempate() -> dict:
    base = {"tipo": "automatizacion", "sectores": ["transversal"], "rutas": ["procesos"], "dolores": [],
            "nivel_min": 1, "nivel_max": 5, "adopcion": 3, "riesgo": 2,
            "ahorro": {"horas_tarea_mes": {}, "porcentaje": 0}}
    cat = copy.deepcopy(metodologia.catalogo_casos())
    cat["casos"] = [
        {**base, "id": "z_facil", "nombre": "Z", "esfuerzo": 1, "valor": 3},
        {**base, "id": "b_valioso", "nombre": "B", "esfuerzo": 2, "valor": 5},
        {**base, "id": "c_igual", "nombre": "C", "esfuerzo": 2, "valor": 4},
        {**base, "id": "a_igual", "nombre": "A", "esfuerzo": 2, "valor": 4},
        {**base, "id": "d_dificil", "nombre": "D", "esfuerzo": 5, "valor": 5},
        {**base, "id": "e_sobra", "nombre": "E", "esfuerzo": 5, "valor": 4},
    ]
    return cat


def test_desempate_esfuerzo_valor_id():
    rutas = [{"ruta": "procesos", "nivel": "critica"}]
    casos = seleccionar_casos("Otro", [], rutas, 3, _catalogo_desempate())
    assert [c["id"] for c in casos] == ["z_facil", "b_valioso", "a_igual", "c_igual", "d_dificil"]


def test_completa_con_habilitacion_si_hay_menos_de_3():
    cat = _catalogo_desempate()
    for c in cat["casos"]:
        c["nivel_min"] = c["nivel_max"] = 5
    cat["casos"][0]["nivel_min"] = 1                         # solo z_facil aplica en nivel 1
    cat["casos"] += [{**cat["casos"][1], "id": "hab_1", "tipo": "habilitacion", "nivel_min": 4},
                     {**cat["casos"][1], "id": "hab_2", "tipo": "habilitacion", "nivel_min": 4}]
    casos = seleccionar_casos("Otro", [], [{"ruta": "procesos", "nivel": "baja"}], 1, cat)
    assert [c["id"] for c in casos] == ["z_facil", "hab_1", "hab_2"]


# --- Valor ----------------------------------------------------------------------------
def test_valor_con_formula_y_supuestos():
    cat = metodologia.catalogo_casos()
    caso = next(c for c in cat["casos"] if c["id"] == "cap_pedidos_estructurada")
    v = estimar(caso, "51-200", cat)
    # 160 h/mes × 0.5 = 80 h; 80 × 35.000 = 2.800.000 COP/mes; rango ±30 %
    assert v["horas_ahorradas_mes"] == 80
    assert v["valor_mes_cop"] == 2_800_000
    assert (v["rango_cop"]["minimo"], v["rango_cop"]["maximo"]) == (1_960_000, 3_640_000)
    assert v["orientativo"] is True
    assert "horas_tarea_mes" in v["formula"] and "costo_hora" in v["formula"]
    assert v["supuestos"] == {"horas_tarea_mes": 160, "porcentaje_ahorro": 0.5, "costo_hora_cop": 35000,
                              "tamano": "51-200"}


def test_cada_caso_del_diagnostico_trae_valor_y_matriz():
    d = diagnosticar(CASO["encuesta"])
    for c in d["casos_uso"]:
        assert {"impacto", "esfuerzo", "cuadrante", "puntaje_priorizacion"} <= set(c)
        assert c["valor_estimado"]["orientativo"] is True
        assert c["valor_estimado"]["supuestos"]["tamano"] == "51-200"


def test_cambiar_una_cifra_del_catalogo_no_exige_codigo():
    cat = copy.deepcopy(metodologia.catalogo_casos())
    cat["costo_hora_cop"]["51-200"] = 50000
    caso = next(c for c in cat["casos"] if c["id"] == "cap_pedidos_estructurada")
    assert estimar(caso, "51-200", cat)["valor_mes_cop"] == 4_000_000
