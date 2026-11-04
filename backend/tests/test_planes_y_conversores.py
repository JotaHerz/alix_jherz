"""Pruebas de planes comerciales y de la conversión híbrida (MarkItDown + conversores propios)."""
import docx
import pandas as pd
import pytest
from pptx import Presentation

from app import metodologia
from app.encuesta.puntuacion import puntuar
from app.ingesta.extractores import FORMATOS_MARKITDOWN, extraer
from app.ingesta.markdown import a_markdown, ajustar_encabezados, dividir_secciones
from app.rutas.criticidad import calcular_rutas, plan_documental


# --- Planes -----------------------------------------------------------------------
def test_planes_heredan_lo_comun_y_sobrescriben():
    esencial = metodologia.politica_carga("esencial")
    empresarial = metodologia.politica_carga("empresarial")
    assert esencial["markdown"]["max_tokens_ficha"] == empresarial["markdown"]["max_tokens_ficha"]   # común
    assert esencial["carga"]["max_archivos_total"] < empresarial["carga"]["max_archivos_total"]
    assert esencial["analisis"]["max_tokens_mes"] < empresarial["analisis"]["max_tokens_mes"]
    assert metodologia.politica_carga()["plan"] == "pendiente"           # sin plan: política previa
    assert metodologia.politica_carga()["carga"]["max_archivos_total"] == 0


def test_plan_desconocido():
    with pytest.raises(ValueError, match="Plan desconocido"):
        metodologia.politica_carga("oro")


def test_todos_los_planes_tienen_los_topes_requeridos():
    for plan in metodologia.planes():
        p = metodologia.politica_carga(plan)
        for clave in ("formatos_permitidos", "max_mb_por_archivo", "max_paginas_pdf",
                      "max_archivos_total", "max_archivos_libres"):
            assert clave in p["carga"], (plan, clave)
        assert {"max_tokens_documento", "max_tokens_ficha"} <= set(p["markdown"])
        assert {"max_tokens_por_busqueda", "max_tokens_por_lectura", "max_tokens_mes"} <= set(p["analisis"])
        assert set(p["cupo_por_nivel"]) == {"critica", "alta", "media", "baja"}


@pytest.mark.parametrize("plan", ["esencial", "profesional", "empresarial"])
def test_plan_documental_por_plan(plan):
    resp = {p["id"]: 2 for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "escala"}
    politica = metodologia.politica_carga(plan)
    rutas = calcular_rutas(puntuar(resp), {"ctx_dolor": "pedidos manuales"})
    sol = plan_documental(rutas, politica)
    assert len(sol) <= politica["carga"]["max_archivos_total"]


def test_planes_mayores_piden_mas_documentos():
    resp = {p["id"]: 2 for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "escala"}
    totales = []
    for plan in ("esencial", "profesional", "empresarial"):
        pol = metodologia.politica_carga(plan)
        totales.append(len(plan_documental(calcular_rutas(puntuar(resp), {}), pol)))
    assert totales == sorted(totales) and totales[0] < totales[-1]


# --- Conversión híbrida -----------------------------------------------------------------
def test_formatos_markitdown_no_incluyen_excel_ni_pdf():
    assert not FORMATOS_MARKITDOWN & {".pdf", ".xlsx", ".xls", ".csv"}


def test_word_con_markitdown(tmp_path):
    d = docx.Document()
    d.add_heading("Procedimiento de despacho", 1)
    d.add_heading("Paso 1", 2)
    d.add_paragraph("La auxiliar digita el pedido.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Rol", "Tiempo", "Auxiliar", "12 min"
    d.save(tmp_path / "proc.docx")

    doc = a_markdown(extraer(tmp_path / "proc.docx"), "proc.docx")
    assert "conversor: markitdown" in doc.markdown
    assert "## Procedimiento de despacho" in doc.markdown          # H1 → '##' para seccionar
    assert "| Rol | Tiempo |" in doc.markdown                      # la tabla se conserva
    assert any(t == "Procedimiento de despacho" for t, _ in dividir_secciones(doc.markdown))


def test_powerpoint_con_markitdown(tmp_path):
    pr = Presentation()
    for i in range(3):
        s = pr.slides.add_slide(pr.slide_layouts[1])
        s.shapes.title.text = f"Eje {i + 1}"
        s.placeholders[1].text = "Reducir errores"
    pr.save(tmp_path / "estrategia.pptx")

    doc = a_markdown(extraer(tmp_path / "estrategia.pptx"), "estrategia.pptx")
    secciones = [t for t, _ in dividir_secciones(doc.markdown)]
    assert secciones == ["Diapositiva 1", "Diapositiva 2", "Diapositiva 3"]
    assert "### Eje 2" in doc.markdown and "<!--" not in doc.markdown


def test_excel_sigue_con_perfil_propio(tmp_path):
    pd.DataFrame({"x": range(1000)}).to_excel(tmp_path / "d.xlsx", index=False)
    doc = a_markdown(extraer(tmp_path / "d.xlsx"), "d.xlsx")
    assert "conversor: alix-perfil-tabular" in doc.markdown and doc.tokens < 1000


def test_ajustar_encabezados():
    assert ajustar_encabezados("# A\n## B") == "## A\n### B"
    assert ajustar_encabezados("## A\n### B") == "## A\n### B"
    assert ajustar_encabezados("sin títulos") == "sin títulos"
