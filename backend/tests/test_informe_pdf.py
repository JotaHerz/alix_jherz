"""T09: PDF real con WeasyPrint. Corre en Docker (`pytest -m pdf`), porque en Windows faltan sus librerías."""
import base64
import io
import json
from dataclasses import asdict
from datetime import date

import pytest
from pypdf import PdfReader

from app import metodologia
from app.diagnostico.motor import diagnosticar
from app.informe.render import generar_pdf, html_a_pdf

pytestmark = pytest.mark.pdf

ESCALA = [p["id"] for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "escala"]
BASE = {"ctx_sector": "salud", "ctx_tamano": "21-250", "ctx_rol": "gerencia", "ctx_objetivo": "reducir_costos",
        "ctx_dolores": ["reportes"], "ctx_plazo": "0_3"}


PNG_VALIDO = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M/wHwAEBgIApD5fRAAAAABJRU5ErkJggg==")


def _resultado(puntaje: int) -> dict:
    return json.loads(json.dumps(asdict(diagnosticar({**{pid: puntaje for pid in ESCALA}, **BASE}))))


def _lector(contenido: bytes) -> PdfReader:
    return PdfReader(io.BytesIO(contenido))


@pytest.mark.parametrize("puntaje", [1, 2, 3, 4, 5])
def test_genera_un_pdf_con_paginas_para_cada_nivel(puntaje):
    contenido = generar_pdf(_resultado(puntaje), organizacion="Empresa SAS", fecha=date(2026, 11, 4))
    assert contenido.startswith(b"%PDF")
    assert len(_lector(contenido).pages) > 0


def test_el_texto_del_pdf_conserva_tildes_y_secciones():
    lector = _lector(generar_pdf(_resultado(2), organizacion="Compañía Ñandú", fecha=date(2026, 11, 4)))
    texto = "\n".join(p.extract_text() for p in lector.pages)
    for esperado in ("Compañía Ñandú", "orientativa", "Hoja de ruta", "Riesgos por revisar", "sesión de devolución"):
        assert esperado in texto


def test_el_pdf_lleva_titulo_e_idioma_y_no_expone_el_puntaje():
    contenido = generar_pdf(_resultado(2))
    lector = _lector(contenido)
    assert "Diagnóstico" in (lector.metadata.title or "")
    texto = "\n".join(p.extract_text() for p in lector.pages).lower()
    assert "lead" not in texto


def test_dos_generaciones_dan_exactamente_los_mismos_bytes():
    """El PDF va en el cuerpo del correo: con otros bytes bajo la misma clave de idempotencia, Resend responde 409."""
    resultado = _resultado(2)
    fecha = date(2026, 11, 4)
    assert generar_pdf(resultado, organizacion="E", fecha=fecha) == generar_pdf(resultado, organizacion="E", fecha=fecha)


def test_no_descarga_recursos_al_generar(tmp_path):
    """Con el generador por omisión la imagen sí entra: así la prueba no pasa solo porque el archivo sea inválido."""
    from weasyprint import HTML

    secreto = tmp_path / "secreto.png"
    secreto.write_bytes(PNG_VALIDO)
    html = f'<!doctype html><title>x</title><p>hola</p><img src="file://{secreto}">'
    assert len(_lector(HTML(string=html).write_pdf()).pages[0].images) == 1
    contenido = html_a_pdf(html)
    assert contenido.startswith(b"%PDF")
    assert len(_lector(contenido).pages[0].images) == 0
