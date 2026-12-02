"""Informe del diagnóstico público (spec 001, REQ-5.1, 5.3, 5.7): HTML con la marca → PDF.

El PDF no se guarda: se regenera desde el `resultado` almacenado del diagnóstico (REQ-5.7).
Seguridad: Jinja2 con autoescape (nombre y organización los escribe el prospecto) y WeasyPrint
sin acceso a archivos ni a la red (`_sin_recursos_externos`).
"""
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app import metodologia
from app.config import config
from app.informe import graficos

PLANTILLAS = Path(__file__).parent / "plantillas"
ROTULO_ORIENTATIVO = "Estimación orientativa"
CUADRANTES = {"victoria_rapida": "Victoria rápida", "proyecto_estrategico": "Proyecto estratégico",
              "mejora_menor": "Mejora menor", "posponer": "Posponer"}
NIVEL_RUTA = {"critica": "Crítica", "alta": "Alta", "media": "Media", "baja": "Baja"}
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre")


def cop(valor: float) -> str:
    """2800000 → "$2.800.000" (formato colombiano)."""
    return "$" + f"{round(valor):,}".replace(",", ".")


def fecha_larga(fecha: datetime) -> str:
    return f"{fecha.day} de {MESES[fecha.month - 1]} de {fecha.year}"


def _entorno() -> Environment:
    entorno = Environment(loader=FileSystemLoader(PLANTILLAS), autoescape=select_autoescape(["html", "j2"]),
                          trim_blocks=True, lstrip_blocks=True)
    entorno.filters["cop"] = cop
    entorno.filters["decimal"] = graficos.decimal
    return entorno


def contexto(resultado: dict, fecha: datetime, destinatario: dict | None = None,
             diagnostico_id: str | None = None) -> dict:
    """Todo lo que pinta la plantilla, desde el resultado guardado (sin volver a calcular)."""
    informe = metodologia.informe()
    nivel = resultado["nivel"]
    agenda = config.alix_url_agenda
    if agenda and diagnostico_id:
        agenda = f"{agenda}?metadata[diagnostico_id]={diagnostico_id}"
    return {
        "r": resultado,
        "descripcion_nivel": resultado["descripcion_nivel"][:1].upper() + resultado["descripcion_nivel"][1:],
        "fecha": fecha_larga(fecha),
        "destinatario": destinatario or {},
        "radar": graficos.radar(resultado["dimensiones"]),
        "matriz": graficos.matriz(resultado["casos_uso"]),
        "cuadrantes": CUADRANTES,
        "nivel_ruta": NIVEL_RUTA,
        "rotulo": ROTULO_ORIENTATIVO,
        "hoja_ruta": informe["hoja_ruta_30_60_90"][nivel],
        "riesgos": informe["checklist_riesgos"],
        "url_agenda": agenda or "https://jherz.tech",
        "versiones": resultado["versiones"],
    }


def html(resultado: dict, fecha: datetime, destinatario: dict | None = None,
         diagnostico_id: str | None = None) -> str:
    return _entorno().get_template("informe.html.j2").render(
        **contexto(resultado, fecha, destinatario, diagnostico_id))


def _sin_recursos_externos(url: str, *args, **kwargs):
    """El informe no carga nada de fuera: ni archivos locales ni red (evita leer file:// o SSRF)."""
    raise ValueError(f"Recurso externo bloqueado en el informe: {url[:40]}")


def pdf(documento_html: str) -> bytes:
    """HTML → PDF con WeasyPrint (corre en Docker: necesita Pango, ver Dockerfile)."""
    from weasyprint import HTML                     # import perezoso: no está en Windows sin GTK
    from weasyprint.urls import URLFetcher

    class SinRecursosExternos(URLFetcher):         # WeasyPrint ≥ 67 exige una subclase de URLFetcher
        def fetch(self, url, headers=None):
            return _sin_recursos_externos(url)

    return HTML(string=documento_html, url_fetcher=SinRecursosExternos()).write_pdf()
