"""HTML → PDF del informe (spec REQ-5.1, 5.7). El PDF no se guarda: se regenera desde el diagnóstico."""
from datetime import date
from pathlib import Path
from typing import NoReturn

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.informe.contexto import armar_contexto

_plantillas = Environment(loader=FileSystemLoader(Path(__file__).parent / "plantillas"), autoescape=True,
                          undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)


def html_informe(resultado: dict, organizacion: str | None = None, fecha: date | None = None,
                 url_agenda: str | None = None) -> str:
    contexto = armar_contexto(resultado, organizacion=organizacion, fecha=fecha, url_agenda=url_agenda)
    return _plantillas.get_template("informe.html.j2").render(**contexto)


def sin_recursos_externos(url: str, *_args, **_kwargs) -> NoReturn:
    """El informe lleva todo en línea. Bloquear descargas evita que un texto malicioso lea archivos o la red interna."""
    raise ValueError("El informe no carga recursos externos.")


def html_a_pdf(html: str) -> bytes:
    # Aquí y no arriba: en Windows faltan sus librerías y el resto de la API debe seguir cargando.
    from weasyprint import HTML
    from weasyprint.urls import URLFetcher

    class SinRecursos(URLFetcher):
        def fetch(self, url, headers=None):
            sin_recursos_externos(url)

    return HTML(string=html, url_fetcher=SinRecursos()).write_pdf()


def generar_pdf(resultado: dict, organizacion: str | None = None, fecha: date | None = None,
                url_agenda: str | None = None) -> bytes:
    return html_a_pdf(html_informe(resultado, organizacion=organizacion, fecha=fecha, url_agenda=url_agenda))
