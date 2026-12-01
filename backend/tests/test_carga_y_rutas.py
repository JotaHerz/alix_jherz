"""Pruebas del proceso encuesta → rutas → plan documental → Markdown con presupuesto."""
import json
from pathlib import Path

import pandas as pd
import pytest
import yaml

from app import metodologia
from app.agente.herramientas import Ejecutor
from app.encuesta.puntuacion import puntuar
from app.ingesta import cuotas
from app.ingesta.extractores import Extraccion
from app.ingesta.markdown import a_markdown, dividir_secciones, estimar_tokens, quitar_repetidas
from app.rutas.criticidad import calcular_rutas, plan_documental

PROF = metodologia.politica_carga("profesional")
CASO = yaml.safe_load((Path(__file__).parents[2] / "evals/casos/empresa_ficticia_01.yaml").read_text(encoding="utf-8"))


def _rutas_caso():
    enc = CASO["encuesta"]
    contexto = {k: v for k, v in enc.items() if k.startswith("ctx_")}
    return calcular_rutas(puntuar({k: v for k, v in enc.items() if k not in contexto}), contexto)


# --- Rutas de criticidad ------------------------------------------------------
def test_dolor_declarado_eleva_la_ruta():
    rutas = {r["ruta"]: r for r in _rutas_caso()}
    # "Los pedidos llegan por WhatsApp y se digitan a mano en Excel"
    assert rutas["procesos"]["relevante"] and rutas["cliente"]["relevante"]
    assert rutas["procesos"]["nivel"] == "critica"
    # cultura (puntaje 2.5, no mencionada) queda por debajo de las relevantes
    assert rutas["cultura"]["criticidad"] < rutas["cliente"]["criticidad"]


def test_rutas_ordenadas_por_criticidad():
    rutas = _rutas_caso()
    assert [r["orden"] for r in rutas] == list(range(1, len(rutas) + 1))
    assert all(a["criticidad"] >= b["criticidad"] for a, b in zip(rutas, rutas[1:]))


def test_plan_documental_respeta_el_tope():
    rutas = _rutas_caso()
    sol = plan_documental(rutas, PROF)
    tope = PROF["carga"]["max_archivos_total"]
    assert len(sol) <= tope
    assert [s["ruta"] for s in sol[:2]] == ["base", "base"]
    # la ruta más crítica recibe documentos; se recorta desde la menos crítica
    assert any(s["ruta"] == rutas[0]["ruta"] for s in sol)
    assert rutas[-1]["cupo_documentos"] <= rutas[0]["cupo_documentos"]
    # dentro de una ruta, primero los imprescindibles
    procesos = [s["prioridad"] for s in sol if s["ruta"] == "procesos"]
    assert procesos == sorted(procesos)


def test_organizacion_madura_pide_pocos_documentos():
    resp = {p["id"]: 5 for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "escala"}
    rutas = calcular_rutas(puntuar(resp), {})
    assert {r["nivel"] for r in rutas} == {"baja"}
    assert len(plan_documental(rutas, PROF)) == 2          # solo los documentos base


# --- Markdown ------------------------------------------------------------------
def test_pdf_a_markdown_quita_encabezados_y_genera_ficha():
    paginas = [f"ACME S.A.S. · Informe 2025\nContenido de la página {i}. " + "texto " * 400 for i in range(1, 6)]
    doc = a_markdown(Extraccion("pdf", paginas=paginas), "informe.pdf", {"ruta": "procesos"})
    assert doc.markdown.split("---", 2)[2].count("ACME S.A.S. · Informe 2025") == 1   # solo su 1.ª aparición
    assert doc.secciones[0] == "## Pág. 1" and len(doc.secciones) == 5
    assert doc.markdown.startswith("---\n") and "tokens_estimados" in doc.markdown
    assert doc.tokens_ficha <= metodologia.politica_carga()["markdown"]["max_tokens_ficha"] + 50
    assert doc.tokens > doc.tokens_ficha


def test_excel_a_markdown_solo_perfil_y_muestra():
    df = pd.DataFrame({"pedido": range(1, 501), "cliente": ["Tienda A", "Tienda B"] * 250,
                       "valor": [1000.0 + i for i in range(500)]})
    doc = a_markdown(Extraccion("excel", hojas={"Pedidos": df}), "pedidos.xlsx")
    assert "## Hoja: Pedidos" in doc.markdown and "Filas: 500" in doc.markdown
    assert "Tienda A (250)" in doc.markdown                        # valores frecuentes
    assert "| 15 |" in doc.markdown and "| 400 |" not in doc.markdown  # solo muestra de 15 filas
    assert doc.tokens < 2000                                        # 500 filas, pocos tokens


def test_quitar_repetidas_no_afecta_documentos_cortos():
    assert quitar_repetidas(["a\nb", "a\nc"]) == (["a\nb", "a\nc"], 0)


def test_quitar_repetidas_es_conservador():
    paginas = [f"Informe ACME\nCalle 10 · Página {i + 1}\nSección {i}: texto {chr(97 + i)}\n"
               f"Detalle propio {chr(97 + i)}\nCierre {chr(97 + i)}" for i in range(10)]
    limpias, quitadas = quitar_repetidas(paginas)
    assert quitadas == 18                                     # encabezado + pie, salvo su 1.ª aparición
    assert "Informe ACME" in limpias[0] and "Informe ACME" not in limpias[5]
    assert all("Detalle propio" in p for p in limpias)        # el cuerpo no se toca
    texto = "\n".join(limpias)
    assert texto.count("Calle 10") == 1                       # nada se pierde del todo
    # una línea presente en solo el 70 % de las páginas no se toca
    parcial = [("Borrador\n" if i < 7 else "") + f"texto {chr(97 + i)}\nmás {chr(97 + i)}\nfin {chr(97 + i)}"
               for i in range(10)]
    assert quitar_repetidas(parcial)[1] == 0


def test_dividir_secciones():
    md = "---\ndocumento: x\n---\n\n# x\n\n## Pág. 1\n\nhola\n\n## Pág. 2\n\nmundo\n"
    assert [t for t, _ in dividir_secciones(md)] == ["Pág. 1", "Pág. 2"]


# --- Cuotas ---------------------------------------------------------------------
def _politica(**cambios):
    p = json.loads(json.dumps(PROF))
    p["carga"].update(cambios)
    return p


def test_cuotas(tmp_path):
    archivo = tmp_path / "doc.pdf"
    archivo.write_bytes(b"%PDF-1.4 contenido")
    vacio = cuotas.EstadoCupo(0, 0, set())

    huella = cuotas.validar(archivo, vacio, con_solicitud=True, politica=PROF)
    assert len(huella) == 64

    with pytest.raises(cuotas.CargaRechazada, match="formato"):
        malo = tmp_path / "x.exe"; malo.write_bytes(b"x")
        cuotas.validar(malo, vacio, True, politica=PROF)
    with pytest.raises(cuotas.CargaRechazada, match="páginas"):
        cuotas.validar(archivo, vacio, True, paginas=500, politica=PROF)
    with pytest.raises(cuotas.CargaRechazada, match="tope"):
        cuotas.validar(archivo, cuotas.EstadoCupo(15, 0, set()), True, politica=PROF)
    with pytest.raises(cuotas.CargaRechazada, match="sin solicitud"):
        cuotas.validar(archivo, cuotas.EstadoCupo(3, 3, set()), False, politica=PROF)
    with pytest.raises(cuotas.CargaRechazada, match="ya fue cargado"):
        cuotas.validar(archivo, cuotas.EstadoCupo(1, 0, {huella}), True, politica=PROF)
    with pytest.raises(cuotas.CargaRechazada, match="MB"):
        cuotas.validar(archivo, vacio, True, politica=_politica(max_mb_por_archivo=0.000001))


# --- Presupuesto en herramientas ------------------------------------------------
class RepoMinimo:
    org = "org-1"

    def organizacion(self):
        return {"fase_actual": 1, "plan": "profesional"}

    def solicitudes(self, estado=None):
        return [{}] * 14

    def estado_cupo(self):
        return cuotas.EstadoCupo(1, 0, set())


def test_busqueda_respeta_tope_de_tokens():
    grande = {"texto": "palabra " * 2000, "fuente": "doc · Pág. 1"}     # ~4.600 tokens c/u
    ej = Ejecutor(RepoMinimo(), buscar=lambda *a: [grande] * 6, listar_docs=None)
    out = json.loads(ej.ejecutar("buscar_documentos", {"consulta": "pedidos"}))
    assert len(out["fragmentos"]) == 1 and out["tokens_usados"] <= out["tope"]


def test_pedir_documento_sin_cupo():
    ej = Ejecutor(RepoMinimo(), buscar=None, listar_docs=None)
    out = json.loads(ej.ejecutar("pedir_documento", {"ruta": "datos", "nombre": "x", "para_que": "y", "prioridad": 2}))
    assert out["ok"] is False and "cupo" in out["motivo"]


def test_estimar_tokens():
    assert estimar_tokens("a" * 350) == 100
