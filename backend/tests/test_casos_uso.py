"""T04: selección de casos de uso, matriz, valor estimado y validador del catálogo."""
import copy
from datetime import date
from itertools import combinations

import pytest

from app import metodologia
from app.diagnostico.casos_uso import matriz, seleccionar_casos, validar_catalogo
from app.diagnostico.motor import diagnosticar
from app.diagnostico.valor import estimar_valor

CATALOGO = metodologia.catalogo_casos_uso()
PREGUNTAS = {p["id"]: p for s in metodologia.encuesta()["secciones"] for p in s["preguntas"]}
ESCALA = [i for i, p in PREGUNTAS.items() if p["tipo"] == "escala"]
SECTORES = [o["id"] for o in PREGUNTAS["ctx_sector"]["opciones"]]
TAMANOS = [o["id"] for o in PREGUNTAS["ctx_tamano"]["opciones"]]
DOLORES = [o["id"] for o in PREGUNTAS["ctx_dolores"]["opciones"]]
POR_ID = {c["id"]: c for c in CATALOGO["casos"]}
RUTAS_BAJAS = [{"ruta": r, "nivel": "baja"} for r in metodologia.rutas()["rutas"]]


def _respuestas(valor: int = 3, **cambios) -> dict:
    return {**{pid: valor for pid in ESCALA}, "ctx_sector": "otro", "ctx_tamano": "21-250", "ctx_rol": "gerencia",
            "ctx_objetivo": "reducir_costos", "ctx_dolores": [], "ctx_plazo": "sin_definir", **cambios}


def _caso(id_: str, **cambios) -> dict:
    return {"id": id_, "nombre": id_, "descripcion": "d", "tipo": "automatizacion", "sectores": ["transversal"],
            "rutas": ["procesos"], "dolores": [], "nivel_min": 1, "nivel_max": 5, "valor": 3, "adopcion": 3,
            "esfuerzo": 3, "riesgo": 3, "ahorro": {"horas_tarea_mes": {t: 10 for t in TAMANOS}, "porcentaje": 0.5},
            **cambios}


def _catalogo(*casos: dict, **seleccion) -> dict:
    return {**CATALOGO, "casos": list(casos), "seleccion": {**CATALOGO["seleccion"], **seleccion}}


def _ids(casos: list[dict]) -> list[str]:
    return [c["id"] for c in casos]


# --- REQ-2.3 y casos límite de la spec, con el catálogo real -------------------------------
def test_sector_otro_recibe_solo_casos_transversales():
    d = diagnosticar(_respuestas(3, ctx_sector="otro"))
    assert d.casos_uso and all(c["sectores"] == ["transversal"] for c in d.casos_uso)


def test_el_sector_cambia_los_candidatos():
    otro = seleccionar_casos("otro", ["agendamiento"], RUTAS_BAJAS, 2)
    salud = seleccionar_casos("salud", ["agendamiento"], RUTAS_BAJAS, 2)
    assert "agendamiento_en_linea" not in _ids(otro)
    assert _ids(salud)[0] == "agendamiento_en_linea"


@pytest.mark.parametrize("respuestas", [_respuestas(3), {k: v for k, v in _respuestas(3).items() if k != "ctx_dolores"}],
                         ids=["lista_vacia", "sin_responder"])
def test_sin_dolores_elige_por_sector_rutas_y_nivel(respuestas):
    d = diagnosticar(respuestas)
    assert 3 <= len(d.casos_uso) <= 5
    assert {"afinidad"} <= set(d.casos_uso[0])


@pytest.mark.parametrize("sector", SECTORES)
def test_todo_1_ningun_caso_ia_y_al_menos_uno_de_habilitacion(sector):
    tipos = [c["tipo"] for c in diagnosticar(_respuestas(1, ctx_sector=sector)).casos_uso]
    assert "ia" not in tipos and "habilitacion" in tipos


@pytest.mark.parametrize("sector", SECTORES)
def test_todo_5_ningun_caso_de_habilitacion(sector):
    casos = diagnosticar(_respuestas(5, ctx_sector=sector)).casos_uso
    assert len(casos) >= 3 and "habilitacion" not in [c["tipo"] for c in casos]


@pytest.mark.parametrize("sector", SECTORES)
def test_todo_1_conserva_habilitacion_con_cualquier_combinacion_de_dolores(sector):
    for n in range(4):
        for dolores in combinations(DOLORES, n):
            tipos = [c["tipo"] for c in diagnosticar(_respuestas(1, ctx_sector=sector, ctx_dolores=list(dolores))).casos_uso]
            assert "ia" not in tipos and "habilitacion" in tipos, (sector, dolores)


@pytest.mark.parametrize("sector", SECTORES)
@pytest.mark.parametrize("nivel", range(1, 6))
def test_entre_3_y_5_casos_para_todo_sector_y_nivel(sector, nivel):
    casos = seleccionar_casos(sector, [], RUTAS_BAJAS, nivel)
    assert 3 <= len(casos) <= 5
    assert all(c["nivel_min"] <= nivel <= c["nivel_max"] for c in casos)


# --- Afinidad y desempate ------------------------------------------------------------------
def test_afinidad_cuenta_coincidencias_directas_de_dolores():
    catalogo = _catalogo(_caso("a", dolores=["reportes"]), _caso("b", dolores=["reportes", "documental"]), _caso("c"))
    casos = seleccionar_casos("otro", ["reportes", "documental"], [{"ruta": "procesos", "nivel": "baja"}], 3, catalogo)
    assert [(c["id"], c["afinidad"]) for c in casos] == [("b", 6), ("a", 3), ("c", 0)]


def test_un_dolor_no_da_afinidad_por_compartir_ruta():
    # `reportes` declara la ruta datos en la encuesta; un caso de esa ruta sin el dolor no suma por dolor.
    catalogo = _catalogo(_caso("a", rutas=["datos"]))
    casos = seleccionar_casos("otro", ["reportes"], [{"ruta": "datos", "nivel": "baja"}], 3, catalogo)
    assert casos[0]["afinidad"] == 0


@pytest.mark.parametrize("nivel,esperado", [("critica", 3), ("alta", 2), ("media", 1), ("baja", 0)])
def test_afinidad_usa_el_peso_de_la_mejor_ruta_del_caso(nivel, esperado):
    catalogo = _catalogo(_caso("a", rutas=["datos", "procesos"]))
    rutas = [{"ruta": "datos", "nivel": "baja"}, {"ruta": "procesos", "nivel": nivel}, {"ruta": "cliente", "nivel": "critica"}]
    assert seleccionar_casos("otro", [], rutas, 3, catalogo)[0]["afinidad"] == esperado


def test_desempate_menor_esfuerzo_luego_mayor_valor_luego_id():
    catalogo = _catalogo(_caso("d", esfuerzo=4, valor=5), _caso("c", esfuerzo=2, valor=3),
                         _caso("b", esfuerzo=2, valor=4), _caso("a", esfuerzo=2, valor=3))
    assert _ids(seleccionar_casos("otro", [], RUTAS_BAJAS, 3, catalogo)) == ["b", "a", "c", "d"]


def test_el_orden_no_depende_del_orden_del_catalogo():
    casos = [_caso(x, esfuerzo=e) for x, e in zip("abcdef", [3, 1, 3, 2, 1, 2])]
    salidas = {tuple(_ids(seleccionar_casos("otro", [], RUTAS_BAJAS, 3, _catalogo(*orden))))
               for orden in (casos, casos[::-1])}
    assert salidas == {("b", "e", "d", "f", "a")}


def test_toma_el_maximo_del_catalogo():
    catalogo = _catalogo(*[_caso(x) for x in "abcdefg"])
    assert len(seleccionar_casos("otro", [], RUTAS_BAJAS, 3, catalogo)) == 5


# --- Los parámetros salen de `seleccion:` --------------------------------------------------
def test_peso_dolor_se_lee_de_seleccion():
    catalogo = _catalogo(_caso("a", dolores=["reportes"]), peso_dolor=7)
    assert seleccionar_casos("otro", ["reportes"], RUTAS_BAJAS, 3, catalogo)[0]["afinidad"] == 7


def test_peso_criticidad_se_lee_de_seleccion():
    catalogo = _catalogo(_caso("a"), peso_criticidad={"critica": 9, "alta": 8, "media": 7, "baja": 6})
    assert seleccionar_casos("otro", [], RUTAS_BAJAS, 3, catalogo)[0]["afinidad"] == 6


def test_desempate_se_lee_de_seleccion():
    catalogo = _catalogo(_caso("a", esfuerzo=2, riesgo=5), _caso("b", esfuerzo=4, riesgo=1),
                         desempate=[{"campo": "riesgo", "orden": "asc"}, {"campo": "id", "orden": "asc"}])
    assert _ids(seleccionar_casos("otro", [], RUTAS_BAJAS, 3, catalogo)) == ["b", "a"]


def test_maximo_se_lee_de_seleccion():
    catalogo = _catalogo(*[_caso(x) for x in "abcd"], maximo=3)
    assert len(seleccionar_casos("otro", [], RUTAS_BAJAS, 3, catalogo)) == 3


def test_rango_se_lee_de_seleccion():
    catalogo = _catalogo(rango_valor=0.5)
    rango = estimar_valor(POR_ID["cap_pedidos_estructurada"], "21-250", catalogo)["rango_mes"]
    assert rango == {"minimo": 1400000, "maximo": 4200000}


def test_la_seleccion_no_altera_el_catalogo_cargado():
    antes = copy.deepcopy(CATALOGO)
    casos = seleccionar_casos("otro", [], RUTAS_BAJAS, 2)
    casos[0]["rutas"].append("x")
    assert CATALOGO == antes


# --- Matriz --------------------------------------------------------------------------------
def test_matriz_usa_la_rubrica_de_priorizacion():
    filas = {f["id"]: f for f in matriz([POR_ID["cap_pedidos_estructurada"], POR_ID["integracion_sistemas"]])}
    assert filas["cap_pedidos_estructurada"]["cuadrante"] == "victoria_rapida"
    assert filas["integracion_sistemas"]["cuadrante"] == "proyecto_estrategico"
    # (4−1)/4 × 0,40 + (4−1)/4 × 0,20 + (1 − 1/4) × 0,25 + (1 − 1/4) × 0,15 = 0,75
    assert filas["cap_pedidos_estructurada"]["puntaje"] == 75.0
    assert set(filas["integracion_sistemas"]) == {"id", "nombre", "valor", "esfuerzo", "puntaje", "cuadrante", "ola"}


def test_diagnostico_trae_matriz_y_valor_de_los_mismos_casos():
    d = diagnosticar(_respuestas(2, ctx_sector="salud", ctx_dolores=["agendamiento"], ctx_tamano="21-250"))
    ids = set(_ids(d.casos_uso))
    assert 3 <= len(ids) <= 5
    assert set(_ids(d.matriz)) == ids
    assert {v["caso"] for v in d.valor_estimado} == ids


# --- Valor (REQ-5.2 y 5.3) -----------------------------------------------------------------
def test_valor_aplica_las_dos_formulas_con_el_tamano():
    # 160 h × 0,5 = 80 h; 80 h × 35 000 = 2 800 000; ±30 % = 1 960 000 a 3 640 000
    v = estimar_valor(POR_ID["cap_pedidos_estructurada"], "21-250")
    assert (v["horas_ahorradas_mes"], v["valor_mes"]) == (80, 2800000)
    assert v["rango_mes"] == {"minimo": 1960000, "maximo": 3640000}


def test_valor_es_exacto_sin_errores_de_coma_flotante():
    # 8 h × 0,7 en binario da 5,6000000000000005; 15 h × 0,45 = 6,75 no se redondea
    assert estimar_valor(POR_ID["tablero_indicadores"], "0-20")["horas_ahorradas_mes"] == 5.6
    v = estimar_valor(POR_ID["agendamiento_en_linea"], "0-20")
    assert (v["horas_ahorradas_mes"], v["valor_mes"]) == (6.75, 168750)
    assert v["rango_mes"] == {"minimo": 118125, "maximo": 219375}


def test_valor_cambia_con_el_tamano():
    valores = [estimar_valor(POR_ID["cap_pedidos_estructurada"], t)["valor_mes"] for t in TAMANOS]
    assert valores == sorted(valores) and len(set(valores)) == len(TAMANOS)


@pytest.mark.parametrize("caso", CATALOGO["casos"], ids=lambda c: c["id"])
@pytest.mark.parametrize("tamano", TAMANOS)
def test_cada_valor_trae_formula_supuestos_y_rotulo_orientativo(caso, tamano):
    v = estimar_valor(caso, tamano)
    assert "×" in v["formula"]
    assert v["supuestos"] == {"tamano": tamano, "horas_tarea_mes": caso["ahorro"]["horas_tarea_mes"][tamano],
                              "porcentaje_ahorro": caso["ahorro"]["porcentaje"],
                              "costo_hora": CATALOGO["costo_hora_cop"][tamano], "moneda": "COP"}
    assert "orientativa" in v["rotulo"].lower()
    assert "promesa" in v["aviso"].lower()
    assert v["rango_mes"]["minimo"] <= v["valor_mes"] <= v["rango_mes"]["maximo"]


# --- Validador del catálogo ----------------------------------------------------------------
def test_el_catalogo_real_es_valido():
    assert validar_catalogo(CATALOGO) == []


def _mutar(ruta: tuple, valor: object) -> dict:
    catalogo = copy.deepcopy(CATALOGO)
    nodo = catalogo
    for paso in ruta[:-1]:
        nodo = nodo[paso]
    if valor is KeyError:
        del nodo[ruta[-1]]
    else:
        nodo[ruta[-1]] = valor
    return catalogo


@pytest.mark.parametrize("ruta,valor,texto", [
    (("casos", 0, "nombre"), KeyError, "nombre"),
    (("casos", 0, "tipo"), "magia", "tipo"),
    (("casos", 0, "sectores"), ["marte"], "sectores"),
    (("casos", 0, "sectores"), [], "sectores"),
    (("casos", 0, "rutas"), ["no_existe"], "rutas"),
    (("casos", 0, "rutas"), [], "rutas"),
    (("casos", 0, "dolores"), ["no_existe"], "dolores"),
    (("casos", 0, "nivel_min"), 0, "nivel_min"),
    (("casos", 0, "nivel_max"), 6, "nivel_max"),
    (("casos", 0, "nivel_max"), 0, "nivel"),
    (("casos", 0, "valor"), 6, "valor"),
    (("casos", 0, "adopcion"), 0, "adopcion"),
    (("casos", 0, "esfuerzo"), 2.5, "esfuerzo"),
    (("casos", 0, "riesgo"), "alto", "riesgo"),
    (("casos", 0, "ahorro", "porcentaje"), 1.5, "porcentaje"),
    (("casos", 0, "ahorro", "horas_tarea_mes", "21-250"), -1, "horas_tarea_mes"),
    (("casos", 0, "ahorro", "horas_tarea_mes", "21-250"), KeyError, "horas_tarea_mes"),
    (("costo_hora_cop", "21-250"), 0, "costo_hora_cop"),
    (("costo_hora_cop", "21-250"), KeyError, "costo_hora_cop"),
    (("seleccion", "peso_dolor"), -1, "peso_dolor"),
    (("seleccion", "peso_criticidad", "alta"), KeyError, "peso_criticidad"),
    (("seleccion", "desempate"), [{"campo": "esfuerzo", "orden": "asc"}], "desempate"),
    (("seleccion", "desempate", 0, "campo"), "no_existe", "desempate"),
    (("seleccion", "desempate", 0, "orden"), "lateral", "desempate"),
    (("seleccion", "rango_valor"), 1.5, "rango_valor"),
    (("seleccion", "rango_valor"), KeyError, "rango_valor"),
    (("seleccion", "maximo"), 2, "maximo"),
    (("seleccion", "rotulo_valor"), "Valor seguro", "rotulo_valor"),
    (("seleccion", "formula_valor"), KeyError, "formula_valor"),
    (("validacion", "estado"), "quizas", "validacion"),
    (("validacion",), KeyError, "validacion"),
])
def test_el_validador_detecta_catalogos_mal_formados(ruta, valor, texto):
    errores = validar_catalogo(_mutar(ruta, valor))
    assert any(texto in e for e in errores), errores


def test_el_validador_detecta_ids_repetidos():
    catalogo = copy.deepcopy(CATALOGO)
    catalogo["casos"][1]["id"] = catalogo["casos"][0]["id"]
    assert any("repetido" in e for e in validar_catalogo(catalogo))


def test_el_validador_exige_candidatos_minimos_por_sector_y_nivel():
    catalogo = {**CATALOGO, "casos": [c for c in CATALOGO["casos"] if c["nivel_max"] < 5]}
    errores = validar_catalogo(catalogo)
    assert any("otro" in e and "nivel 5" in e for e in errores), errores


@pytest.mark.parametrize("bloque", [{"estado": "validado", "validado_por": None, "fecha": date(2026, 11, 3)},
                                    {"estado": "validado", "validado_por": "JHERZ", "fecha": None},
                                    {"estado": "validado", "validado_por": "JHERZ", "fecha": "ayer"}])
def test_validado_exige_quien_y_fecha(bloque):
    assert any("validacion" in e for e in validar_catalogo({**CATALOGO, "validacion": bloque}))


def test_validado_con_quien_y_fecha_es_valido():
    bloque = {"estado": "validado", "validado_por": "JHERZ", "fecha": date(2026, 11, 3)}
    assert validar_catalogo({**CATALOGO, "validacion": bloque}) == []


# Lo decide una persona de JHERZ, no el código. Al validar, esta prueba pasa y `strict` obliga a quitar la marca.
@pytest.mark.xfail(strict=True, reason="casos_uso.yaml sigue pendiente de validar por JHERZ (T04 abierta)")
def test_el_catalogo_registra_quien_valido_y_la_fecha():
    validacion = CATALOGO["validacion"]
    assert validacion["estado"] == "validado"
    assert validacion["validado_por"] and isinstance(validacion["fecha"], date)
