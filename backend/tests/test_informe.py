"""T09: contexto, radar y HTML del informe (spec REQ-5.1, 5.3, 5.7). El PDF real se prueba en `test_informe_pdf.py`."""
import copy
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import asdict
from datetime import date

import pytest

from app import metodologia
from app.diagnostico.motor import diagnosticar
from app.informe.contexto import armar_contexto, formato_pesos
from app.informe.radar import radar_svg
from app.informe.render import html_informe, sin_recursos_externos

ESCALA = [p["id"] for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "escala"]
BASE = {"ctx_sector": "salud", "ctx_tamano": "21-250", "ctx_rol": "gerencia", "ctx_objetivo": "reducir_costos",
        "ctx_dolores": ["reportes"], "ctx_plazo": "0_3"}
INFORME = metodologia.catalogo_informe()


def _resultado(puntaje: int = 2, **cambios) -> dict:
    """Como queda guardado en la base: pasado por JSON."""
    diagnostico = diagnosticar({**{pid: puntaje for pid in ESCALA}, **BASE, **cambios})
    return json.loads(json.dumps(asdict(diagnostico)))


def _seccion(html: str, letra: str) -> str:
    return re.search(rf'<section[^>]*data-seccion="{letra}".*?</section>', html, re.S).group(0)


@pytest.fixture(scope="module")
def html() -> str:
    return html_informe(_resultado(2), organizacion="Empresa SAS", fecha=date(2026, 11, 4))


# --- Secciones de REQ-5.1 -------------------------------------------------------------------
def test_trae_las_secciones_a_a_i_en_orden(html):
    assert re.findall(r'data-seccion="([a-z])"', html) == list("abcdefghi")


def test_a_trae_indice_nivel_y_radar(html):
    resultado = _resultado(2)
    seccion = _seccion(html, "a")
    assert str(resultado["indice"]) in seccion and resultado["nombre_nivel"] in seccion
    assert "<svg" in seccion


def test_b_trae_las_fortalezas_y_todas_las_brechas(html):
    resultado = _resultado(2)
    seccion = _seccion(html, "b")
    for dimension in resultado["brechas"]:
        assert dimension["nombre"] in seccion
    assert len(re.findall(r'data-fortaleza', seccion)) == 2
    assert len(re.findall(r'data-brecha', seccion)) == len(resultado["brechas"])


def test_c_trae_hasta_3_bloqueantes_con_explicacion(html):
    resultado = _resultado(2)
    seccion = _seccion(html, "c")
    assert len(re.findall(r'data-bloqueante', seccion)) == len(resultado["bloqueantes"]) == 3
    for bloqueante in resultado["bloqueantes"]:
        assert bloqueante["nombre"] in seccion and bloqueante["explicacion"] in seccion


def test_todo_en_5_dice_sin_bloqueantes_significativos():
    html = html_informe(_resultado(5))
    seccion = _seccion(html, "c").lower()
    assert "sin bloqueantes significativos" in seccion and "data-bloqueante" not in seccion


def test_d_trae_los_casos_con_nombre_y_descripcion(html):
    casos = _resultado(2)["casos_uso"]
    seccion = _seccion(html, "d")
    assert 3 <= len(casos) <= 5
    for caso in casos:
        assert caso["nombre"] in seccion and caso["descripcion"] in seccion


def test_e_ubica_cada_caso_en_su_cuadrante(html):
    resultado = _resultado(2)
    seccion = _seccion(html, "e")
    for fila in resultado["matriz"]:
        celda = re.search(rf'<td[^>]*data-cuadrante="{fila["cuadrante"]}".*?</td>', seccion, re.S).group(0)
        assert fila["nombre"] in celda


def test_e_muestra_los_cuatro_cuadrantes_aunque_esten_vacios(html):
    seccion = _seccion(html, "e")
    for cuadrante in ("victoria_rapida", "proyecto_estrategico", "mejora_menor", "posponer"):
        assert f'data-cuadrante="{cuadrante}"' in seccion


def test_f_cada_valor_dice_orientativa_y_trae_formula_y_supuestos(html):
    resultado = _resultado(2)
    bloques = re.findall(r'<article[^>]*data-valor.*?</article>', _seccion(html, "f"), re.S)
    assert len(bloques) == len(resultado["valor_estimado"])
    for bloque, valor in zip(bloques, resultado["valor_estimado"]):
        assert "orientativa" in bloque.lower()
        if valor["valor_mes"] == 0:      # `politica_uso_ia`: se prueba aparte
            continue
        assert formato_pesos(valor["supuestos"]["costo_hora"]) in bloque
        assert f'{valor["supuestos"]["horas_tarea_mes"]} h' in bloque
        assert formato_pesos(valor["rango_mes"]["minimo"]) in bloque and formato_pesos(valor["rango_mes"]["maximo"]) in bloque
    assert any(v["valor_mes"] > 0 for v in resultado["valor_estimado"])
    seccion = _seccion(html, "f")
    assert resultado["valor_estimado"][0]["formula"] in seccion and resultado["valor_estimado"][0]["aviso"] in seccion


def test_valor_en_cero_dice_reduce_riesgo_y_no_muestra_cero_pesos():
    resultado = _resultado(2)
    valor = resultado["valor_estimado"][0]
    valor.update(valor_mes=0, horas_ahorradas_mes=0.0, rango_mes={"minimo": 0, "maximo": 0})
    bloque = re.findall(r'<article[^>]*data-valor.*?</article>', _seccion(html_informe(resultado), "f"), re.S)[0]
    assert "reduce riesgo, sin ahorro directo" in bloque.lower()
    assert "orientativa" in bloque.lower()
    assert "$0" not in bloque and "0 h" not in bloque


def test_g_trae_los_cuatro_riesgos_del_checklist(html):
    seccion = _seccion(html, "g")
    assert len(INFORME["checklist_riesgos"]) == 4
    for riesgo in INFORME["checklist_riesgos"]:
        assert riesgo["titulo"] in seccion and riesgo["pregunta"] in seccion


@pytest.mark.parametrize("puntaje, nivel", [(1, 1), (2, 2), (3, 3), (4, 4), (5, 5)])
def test_h_usa_la_hoja_de_ruta_del_nivel(puntaje, nivel):
    seccion = _seccion(html_informe(_resultado(puntaje)), "h")
    for texto in INFORME["hoja_de_ruta"][nivel].values():
        assert texto in seccion
    for dias in (30, 60, 90):
        assert f"{dias} días" in seccion


def test_i_llama_a_agendar_sin_enlace_remite_al_correo(html):
    seccion = _seccion(html, "i")
    assert INFORME["llamado"]["titulo"] in seccion and INFORME["llamado"]["sin_enlace"] in seccion
    assert "<a " not in seccion


def test_i_con_enlace_lo_muestra():
    seccion = _seccion(html_informe(_resultado(2), url_agenda="https://agenda.example/sesion?a=1&b=2"), "i")
    assert 'href="https://agenda.example/sesion?a=1&amp;b=2"' in seccion
    assert INFORME["llamado"]["sin_enlace"] not in seccion


# --- Lo que el informe no debe mostrar ------------------------------------------------------
@pytest.mark.parametrize("prohibido", ["lead_score", "lead score", "peso_correo", "sha256", "afinidad", "recomendacion",
                                       "documentos_necesarios", "versiones"])
def test_no_muestra_datos_internos(prohibido):
    # Directo de asdict: trae también los campos internos que la base no guarda.
    assert prohibido not in html_informe(_resultado(2)).lower()


def test_no_muestra_el_puntaje_interno_ni_el_plan_recomendado():
    resultado = _resultado(2)
    html = html_informe(resultado)
    assert f'>{resultado["lead_score_inicial"]}<' not in html
    assert "plan Profesional" not in html and "Empresarial" not in html


# --- Datos escritos por la persona ----------------------------------------------------------
@pytest.mark.parametrize("ataque", ['<img src="file:///etc/passwd">', "<script>alert(1)</script>", '"><link href="http://x/y" rel=stylesheet>'])
def test_la_organizacion_se_escapa(ataque):
    html = html_informe(_resultado(2), organizacion=ataque)
    assert ataque not in html
    assert "&lt;" in html


def test_la_organizacion_es_opcional_y_la_fecha_tambien():
    """Tras una supresión ya no hay snapshot, pero el informe se debe poder regenerar."""
    html = html_informe(_resultado(2))
    assert "Preparado para" not in html and "de 2026" not in html


def test_muestra_organizacion_y_fecha_en_espanol(html):
    assert "Preparado para" in html and "Empresa SAS" in html
    assert "4 de noviembre de 2026" in html


def test_no_carga_recursos_externos(html):
    assert not re.search(r'(?:src|url\(|href=)["\']?(?:https?:|file:|//)', html)


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://169.254.169.254/latest/meta-data/", "https://ejemplo.co/a.png"])
def test_el_generador_de_pdf_no_descarga_nada(url):
    with pytest.raises(ValueError):
        sin_recursos_externos(url)


# --- Determinismo y regeneración (REQ-5.5, 5.7) -----------------------------------------------
def test_mismo_diagnostico_produce_el_mismo_html():
    resultado = _resultado(3)
    a = html_informe(copy.deepcopy(resultado), organizacion="E", fecha=date(2026, 1, 2))
    b = html_informe(copy.deepcopy(resultado), organizacion="E", fecha=date(2026, 1, 2))
    assert a == b


def test_el_informe_no_modifica_el_resultado_guardado():
    resultado = _resultado(2)
    original = copy.deepcopy(resultado)
    html_informe(resultado)
    assert resultado == original


@pytest.mark.parametrize("campos_ausentes", [("lead_score_inicial", "peso_correo_verificado"), ("versiones",)])
def test_funciona_sin_los_campos_que_la_base_no_necesita(campos_ausentes):
    resultado = _resultado(2)
    for campo in campos_ausentes:
        del resultado[campo]
    assert 'data-seccion="i"' in html_informe(resultado)


# --- Formatos -------------------------------------------------------------------------------
@pytest.mark.parametrize("valor, esperado", [(0, "$0"), (35000, "$35.000"), (1029000, "$1.029.000")])
def test_formato_pesos(valor, esperado):
    assert formato_pesos(valor) == esperado


def test_horas_y_porcentaje_sin_ruido_de_decimales():
    resultado = _resultado(2)
    resultado["valor_estimado"][0].update(horas_ahorradas_mes=2.5)
    resultado["valor_estimado"][0]["supuestos"].update(porcentaje_ahorro=0.07)
    valor = armar_contexto(resultado)["valores"][0]
    assert valor["horas_ahorradas"] == "2,5" and valor["porcentaje"] == "7 %"
    resultado["valor_estimado"][0].update(horas_ahorradas_mes=42.0)
    assert armar_contexto(resultado)["valores"][0]["horas_ahorradas"] == "42"


def test_el_contexto_es_una_lista_explicita_de_campos():
    contexto = armar_contexto(_resultado(2))
    texto = json.dumps(contexto, ensure_ascii=False, default=str)
    assert "lead_score" not in texto and "versiones" not in texto and "recomendacion_plan" not in texto


# --- Catálogo -------------------------------------------------------------------------------
def test_el_catalogo_trae_las_etiquetas_que_usa_el_informe():
    assert set(INFORME["cuadrantes"]) == {"victoria_rapida", "proyecto_estrategico", "mejora_menor", "posponer"}
    assert set(INFORME["niveles_bloqueante"]) == {"critica", "alta", "media"}
    assert INFORME["sin_ahorro"].strip()
    assert {"titulo", "texto", "sin_enlace", "boton"} <= set(INFORME["llamado"])


# --- Radar ----------------------------------------------------------------------------------
def _dimensiones(puntaje: float = 3.0, n: int = 8) -> list[dict]:
    return [{"dimension": f"d{i}", "nombre": f"Dimensión {i}", "puntaje": puntaje, "nivel": int(puntaje)} for i in range(n)]


NS = "{http://www.w3.org/2000/svg}"


def _puntos(svg: str) -> list[tuple[float, float]]:
    raiz = ET.fromstring(str(svg))
    datos = next(p for p in raiz.iter(f"{NS}polygon") if p.get("data-serie") == "puntajes")
    return [tuple(map(float, par.split(","))) for par in datos.get("points").split()]


def test_radar_tiene_un_eje_y_un_vertice_por_dimension():
    raiz = ET.fromstring(str(radar_svg(_dimensiones())))
    assert len([l for l in raiz.iter(f"{NS}line") if l.get("data-eje") is not None]) == 8
    assert len(_puntos(radar_svg(_dimensiones()))) == 8


def test_radar_mayor_puntaje_queda_mas_lejos_del_centro():
    def radio(puntaje: float) -> float:
        x, y = _puntos(radar_svg(_dimensiones(puntaje)))[0]
        centro_x = sum(p[0] for p in _puntos(radar_svg(_dimensiones(puntaje)))) / 8
        centro_y = sum(p[1] for p in _puntos(radar_svg(_dimensiones(puntaje)))) / 8
        return ((x - centro_x) ** 2 + (y - centro_y) ** 2) ** 0.5
    assert radio(1) < radio(2) < radio(3) < radio(4) < radio(5)
    assert radio(1) > 0        # con todo en 1 sigue siendo visible


def test_radar_escapa_los_nombres_y_trae_descripcion():
    dimensiones = _dimensiones()
    dimensiones[0]["nombre"] = "Datos & <analítica>"
    svg = str(radar_svg(dimensiones))
    ET.fromstring(svg)     # lanza si el XML no es válido
    assert "&lt;anal" in svg and "<title>" in svg


def test_radar_es_determinista():
    assert str(radar_svg(_dimensiones(2.5))) == str(radar_svg(_dimensiones(2.5)))


def test_radar_muestra_el_puntaje_con_coma_decimal():
    assert "2,5" in str(radar_svg(_dimensiones(2.5)))
