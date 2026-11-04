"""Extrae el contenido bruto de PDF, Excel/CSV y texto."""
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import pandas as pd
from pypdf import PdfReader


@dataclass
class Extraccion:
    tipo: str                                              # pdf | excel | csv | texto | markitdown
    paginas: list[str] = field(default_factory=list)       # PDF: texto por página
    hojas: dict[str, pd.DataFrame] = field(default_factory=dict)
    texto: str = ""                                        # TXT / MD

    @property
    def vacia(self) -> bool:
        return not (any(p.strip() for p in self.paginas) or self.hojas or self.texto.strip())


def contar_paginas_pdf(ruta: Path) -> int:
    return len(PdfReader(ruta).pages)


# Formatos que convierte MarkItDown (Microsoft, licencia MIT). Excel y PDF NO pasan por
# MarkItDown: el perfil tabular de ALIX usa ~47 veces menos tokens en Excel, y el conversor
# PDF propio marca páginas (para citar) y quita encabezados/pies repetidos.
# Ver docs/decisiones/ADR-002-markitdown.md
FORMATOS_MARKITDOWN = {".docx", ".pptx", ".html", ".htm", ".epub", ".json", ".xml", ".msg"}


@lru_cache
def _markitdown():
    try:
        from markitdown import MarkItDown
    except ImportError as e:                  # pragma: no cover
        raise ValueError("Falta MarkItDown: pip install -e '.[conversores]'") from e
    return MarkItDown(enable_plugins=False)


def extraer(ruta: Path) -> Extraccion:
    ext = ruta.suffix.lower()
    if ext in FORMATOS_MARKITDOWN:
        from app.ingesta.markdown import normalizar_markitdown
        md = _markitdown().convert(str(ruta)).markdown
        return Extraccion("markitdown", texto=normalizar_markitdown(md, ext))
    if ext == ".pdf":
        return Extraccion("pdf", paginas=[(p.extract_text() or "") for p in PdfReader(ruta).pages])
    if ext in (".xlsx", ".xlsm", ".xls"):
        return Extraccion("excel", hojas=_limpiar(pd.read_excel(ruta, sheet_name=None)))
    if ext == ".csv":
        return Extraccion("csv", hojas=_limpiar({ruta.stem: pd.read_csv(ruta)}))
    if ext in (".txt", ".md"):
        return Extraccion("texto", texto=ruta.read_text(encoding="utf-8", errors="replace"))
    raise ValueError(f"Formato no soportado: {ext}")


def _limpiar(hojas: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    salida = {}
    for nombre, df in hojas.items():
        df = df.dropna(how="all").dropna(axis=1, how="all")
        if df.empty:
            continue
        df.columns = [str(c).strip() for c in df.columns]
        salida[str(nombre)] = df.reset_index(drop=True)
    return salida


def filas(df: pd.DataFrame) -> list[dict]:
    """Filas en formato serializable para datos_tabulares."""
    return df.astype(object).where(df.notna(), None).to_dict(orient="records")
