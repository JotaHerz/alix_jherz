"""Informe del diagnóstico público (spec 001, T09). Las pruebas del PDF (`-m pdf`) corren en Docker:

    docker build -t alix-api . && docker run --rm alix-api python -m pytest -m pdf
"""
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

from app.diagnostico.motor import diagnosticar
from app.informe import graficos
from app.informe.generar import cop, html, pdf

CASO = yaml.safe_load((Path(__file__).parents[2] / "evals/casos/empresa_ficticia_01.yaml").read_text(encoding="utf-8"))
FECHA = datetime(2026, 12, 1, tzinfo=timezone.utc)
DESTINATARIO = {"nombre": "Ana Prueba", "organizacion": "Distribuidora Andina (ficticia)"}


@pytest.fixture(scope="module")
def resultado():
    return diagnosticar(CASO["encuesta"])


@pytest.fixture(scope="module")
def documento(resultado):
    return html(resultado, FECHA, DESTINATARIO, "d-123")


def test_nueve_secciones_en_orden(documento):
    assert re.findall(r'data-seccion="([a-i])"', documento) == list("abcdefghi")


def test_cada_valor_es_orientativo(documento, resultado):
    filas = re.findall(r'<tr data-valor="[^"]+">(.*?)</tr>', documento, flags=re.S)
    assert len(filas) == len(resultado["casos_uso"]) >= 3
    assert all("orientativa" in f for f in filas)


def test_valor_cero_se_muestra_como_no_monetario(documento):
    fila = re.search(r'<tr data-valor="politica_uso_ia">(.*?)</tr>', documento, flags=re.S).group(1)
    assert "Valor no monetario" in fila and "$0" not in fila


def test_contenido_clave(documento, resultado):
    assert "21" in documento and "Inicial" in documento
    for b in resultado["bloqueantes"]:
        assert b["explicacion"][:40] in documento
    assert "$2.800.000" in documento                           # Captura de pedidos, 51-200
    assert "Agendar sesión de devolución" in documento
    assert "lead_score" not in documento and "lead score" not in documento.lower()


def test_datos_del_prospecto_se_escapan(resultado):
    documento = html(resultado, FECHA, {"nombre": "<script>alert(1)</script>",
                                        "organizacion": '<img src="file:///etc/passwd">'})
    assert "<script>alert" not in documento and '<img src="file' not in documento
    assert "&lt;script&gt;" in documento


def test_se_regenera_igual_desde_el_resultado_guardado(resultado, documento):
    guardado = json.loads(json.dumps(resultado))                # como sale de la columna jsonb (REQ-5.7)
    assert html(guardado, FECHA, DESTINATARIO, "d-123") == documento


def test_formato_cop():
    assert (cop(2_800_000), cop(420000), cop(0)) == ("$2.800.000", "$420.000", "$0")


def test_radar_y_matriz(resultado):
    svg = graficos.radar(resultado["dimensiones"])
    assert svg.count("<line") == 8 and svg.count("<polygon") == 6        # 5 anillos + la figura
    assert graficos.matriz(resultado["casos_uso"]).count("<circle") == len(resultado["casos_uso"])


# --- PDF (requiere WeasyPrint: Docker) -----------------------------------------------------
@pytest.mark.pdf
def test_pdf_se_genera_con_paginas(documento):
    pytest.importorskip("weasyprint")
    from pypdf import PdfReader
    contenido = pdf(documento)
    assert contenido.startswith(b"%PDF")
    lector = PdfReader(io.BytesIO(contenido))
    assert len(lector.pages) >= 2
    texto = "".join(p.extract_text() for p in lector.pages)
    assert "Diagnóstico de madurez digital" in texto and "orientativa" in texto


@pytest.mark.pdf
def test_pdf_no_carga_recursos_externos():
    pytest.importorskip("weasyprint")
    pedidos = []
    from app.informe import generar
    original = generar._sin_recursos_externos

    def espia(url, *a, **k):
        pedidos.append(url)
        return original(url, *a, **k)

    generar._sin_recursos_externos = espia
    try:
        contenido = pdf('<p>x</p><img src="file:///etc/passwd"><img src="http://169.254.169.254/">')
    finally:
        generar._sin_recursos_externos = original
    assert contenido.startswith(b"%PDF") and len(pedidos) == 2     # se intentaron y se bloquearon
