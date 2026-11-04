"""T05: lead score interno (spec REQ-7.1, plan §5). Los pesos y factores vienen del YAML."""
import copy
from itertools import product

import pytest
import yaml

from app import metodologia
from app.diagnostico.lead_score import calcular_lead_score, lead_score_actual, validar_politica
from app.diagnostico.motor import diagnosticar
from app.diagnostico.versiones import VERSION_MOTOR, versiones

POLITICA = metodologia.politica_lead_score()
PREGUNTAS = {p["id"]: p for s in metodologia.encuesta()["secciones"] for p in s["preguntas"]}
ESCALA = [pid for pid, p in PREGUNTAS.items() if p["tipo"] == "escala"]


def _contexto(tamano: str = "21-250", rol: str = "gerencia", plazo: str = "sin_definir") -> dict:
    return {"ctx_tamano": tamano, "ctx_rol": rol, "ctx_plazo": plazo}


def _completas(valor: int = 3, **cambios) -> dict:
    return {**{pid: valor for pid in ESCALA}, "ctx_sector": "otro", "ctx_objetivo": "reducir_costos",
            "ctx_dolores": [], **_contexto(), **cambios}


def _todas_las_combinaciones():
    return product(*(POLITICA["factores"][c] for c in ("tamano", "rol", "plazo", "madurez")))


def _con_pesos(tmp_path, **pesos) -> dict:
    """Pasa por un YAML real: el cambio de peso no toca el código."""
    politica = copy.deepcopy(POLITICA)
    politica["pesos"].update(pesos)
    ruta = tmp_path / "lead_score.yaml"
    ruta.write_text(yaml.safe_dump(politica, allow_unicode=True), encoding="utf-8")
    return yaml.safe_load(ruta.read_text(encoding="utf-8"))


# --- Política ---------------------------------------------------------------------------
def test_el_yaml_trae_los_pesos_de_d7_y_suman_100():
    assert POLITICA["pesos"] == {"tamano": 25, "rol": 25, "plazo": 25, "madurez": 15, "correo_verificado": 10}
    assert sum(POLITICA["pesos"].values()) == 100


def test_tamano_usa_los_rangos_y_factores_decididos_por_jacob():
    assert POLITICA["factores"]["tamano"] == {"0-20": 0.25, "21-250": 0.5, "251-1000": 0.75, "Más de 1000": 1}


def test_la_politica_del_repositorio_es_valida():
    assert validar_politica(POLITICA) == []


@pytest.mark.parametrize("cambio, texto", [
    (lambda p: p["pesos"].update(tamano=26), "suman"),
    (lambda p: p["pesos"].pop("rol"), "pesos"),
    (lambda p: p["pesos"].update(rol=24.5, plazo=25.5), "entero"),
    (lambda p: p["pesos"].update(rol=-5, plazo=55), "entero"),
    (lambda p: p["pesos"].update(rol=True), "entero"),
    (lambda p: p["factores"]["rol"].pop("gerencia"), "rol"),
    (lambda p: p["factores"]["plazo"].update(inventado=1), "plazo"),
    (lambda p: p["factores"]["madurez"].pop(5), "madurez"),
    (lambda p: p["factores"]["tamano"].update({"0-20": 1.5}), "tamano"),
    (lambda p: p["factores"]["tamano"].update({"0-20": -0.1}), "tamano"),
    (lambda p: p["factores"]["rol"].update(gerencia="alto"), "rol"),
    (lambda p: p["factores"].pop("madurez"), "madurez"),
])
def test_el_validador_detecta_politicas_mal_formadas(cambio, texto):
    politica = copy.deepcopy(POLITICA)
    cambio(politica)
    assert any(texto in e for e in validar_politica(politica))


# --- Extremos y casos a mano ------------------------------------------------------------
def test_extremo_maximo_sin_verificar_es_90_y_verificado_100():
    contexto = _contexto("Más de 1000", "gerencia", "0_3")
    assert calcular_lead_score(contexto, 3) == 90
    assert calcular_lead_score(contexto, 3, correo_verificado=True) == 100


def test_extremo_minimo_sin_verificar_es_6_y_verificado_16():
    # 25 × 0,25 = 6,25 → 6
    contexto = _contexto("0-20", "otro", "sin_definir")
    assert calcular_lead_score(contexto, 5) == 6
    assert calcular_lead_score(contexto, 5, correo_verificado=True) == 16


def test_perfil_intermedio_calculado_a_mano():
    # 25×0,25 + 25×0,6 + 25×0,6 + 15×0,5 = 6,25 + 15 + 15 + 7,5 = 43,75 → 44
    assert calcular_lead_score(_contexto("0-20", "lider_area", "3_6"), 1) == 44


def test_la_mitad_exacta_redondea_hacia_arriba():
    # 25×0,5 = 12,5: el redondeo de Python daría 12 (al par).
    assert calcular_lead_score(_contexto("21-250", "otro", "sin_definir"), 5) == 13


@pytest.mark.parametrize("nivel, esperado", [(1, 7.5), (2, 15), (3, 15), (4, 7.5), (5, 0)])
def test_los_niveles_2_y_3_puntuan_mas_en_madurez(nivel, esperado):
    assert POLITICA["factores"]["madurez"][nivel] * POLITICA["pesos"]["madurez"] == esperado


def test_todas_las_combinaciones_quedan_entre_0_y_100():
    for tamano, rol, plazo, nivel in _todas_las_combinaciones():
        contexto = _contexto(tamano, rol, plazo)
        assert 6 <= calcular_lead_score(contexto, nivel) <= 90
        assert 16 <= calcular_lead_score(contexto, nivel, correo_verificado=True) <= 100


def test_solo_cuentan_tamano_rol_plazo_y_madurez():
    # Sector, objetivo y dolores no entran al puntaje.
    a = diagnosticar(_completas(ctx_sector="otro", ctx_objetivo="reducir_costos", ctx_dolores=[]))
    b = diagnosticar(_completas(ctx_sector="salud", ctx_objetivo="crecer_ventas", ctx_dolores=["reportes"]))
    assert a.lead_score_inicial == b.lead_score_inicial


# --- Verificar suma exactamente el peso configurado -----------------------------------------
def test_verificar_suma_exactamente_el_peso_en_todas_las_combinaciones():
    for tamano, rol, plazo, nivel in _todas_las_combinaciones():
        contexto = _contexto(tamano, rol, plazo)
        diferencia = calcular_lead_score(contexto, nivel, True) - calcular_lead_score(contexto, nivel)
        assert diferencia == POLITICA["pesos"]["correo_verificado"]


@pytest.mark.parametrize("peso", [0, 7, 20])
def test_verificar_suma_exactamente_otro_peso_del_yaml(tmp_path, peso):
    politica = _con_pesos(tmp_path, correo_verificado=peso, madurez=25 - peso)
    assert validar_politica(politica) == []
    for tamano, rol, plazo, nivel in _todas_las_combinaciones():
        contexto = _contexto(tamano, rol, plazo)
        verificado = calcular_lead_score(contexto, nivel, True, politica)
        assert verificado - calcular_lead_score(contexto, nivel, False, politica) == peso
        assert verificado <= 100


def test_cambiar_un_peso_en_el_yaml_cambia_el_resultado_sin_tocar_codigo(tmp_path):
    contexto = _contexto("Más de 1000", "otro", "sin_definir")
    assert calcular_lead_score(contexto, 5) == 25
    politica = _con_pesos(tmp_path, tamano=40, rol=10)
    assert calcular_lead_score(contexto, 5, politica=politica) == 40


# --- Puntaje actual: inicial + peso guardado ------------------------------------------------
def test_actual_sin_verificar_es_el_inicial():
    assert lead_score_actual(44, 10, correo_verificado=False) == 44


def test_actual_verificado_suma_el_peso_guardado():
    assert lead_score_actual(44, 7, correo_verificado=True) == 51


def test_actual_es_idempotente_y_no_depende_del_yaml_vigente(monkeypatch):
    # Se calcula desde lo guardado: repetir no acumula y cambiar el YAML no altera el resultado.
    primera = lead_score_actual(44, 10, correo_verificado=True)
    monkeypatch.setattr(metodologia, "politica_lead_score", lambda: {"pesos": {"correo_verificado": 99}})
    assert lead_score_actual(44, 10, correo_verificado=True) == primera == 54


# --- Motor ------------------------------------------------------------------------------
def test_diagnosticar_guarda_el_inicial_sin_verificar_y_el_peso_vigente():
    d = diagnosticar(_completas(3, ctx_tamano="Más de 1000", ctx_rol="gerencia", ctx_plazo="0_3"))
    assert (d.nivel, d.lead_score_inicial, d.peso_correo_verificado) == (3, 90, 10)


def test_diagnosticar_usa_el_nivel_global_del_diagnostico():
    contexto = {"ctx_tamano": "0-20", "ctx_rol": "otro", "ctx_plazo": "sin_definir"}
    assert diagnosticar(_completas(5, **contexto)).lead_score_inicial == 6
    assert diagnosticar(_completas(1, **contexto)).lead_score_inicial == 14    # 6,25 + 7,5 = 13,75 → 14


def test_diagnosticar_lee_los_pesos_de_la_politica(monkeypatch, tmp_path):
    politica = _con_pesos(tmp_path, correo_verificado=20, madurez=5)
    monkeypatch.setattr(metodologia, "politica_lead_score", lambda: politica)
    d = diagnosticar(_completas(3, ctx_tamano="Más de 1000", ctx_rol="gerencia", ctx_plazo="0_3"))
    assert (d.lead_score_inicial, d.peso_correo_verificado) == (80, 20)


# --- Versiones (la prueba de las 8 entradas, pendiente desde T03) ---------------------------
def test_versiones_traen_las_8_entradas_y_el_motor():
    salida = versiones()
    assert salida.pop("motor") == VERSION_MOTOR
    assert set(salida) == {"encuesta", "madurez", "priorizacion", "rutas", "carga", "casos_uso", "informe", "lead_score"}
    assert salida["lead_score"]["version"] == POLITICA["version"]
    assert len(salida["lead_score"]["sha256"]) == 12
