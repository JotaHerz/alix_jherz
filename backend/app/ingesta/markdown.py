"""Convierte una extracción en un .md normalizado y en una ficha corta, con control de tokens."""
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date

import pandas as pd
import yaml

from app import metodologia
from app.ingesta.extractores import Extraccion


@dataclass
class DocumentoMd:
    markdown: str
    ficha: str
    tokens: int
    tokens_ficha: int
    secciones: list[str]


def estimar_tokens(texto: str, politica: dict | None = None) -> int:
    """Estimación rápida. Reemplazable por el conteo exacto de la API si se necesita precisión."""
    cpt = (politica or metodologia.politica_carga())["markdown"]["caracteres_por_token"]
    return math.ceil(len(texto) / cpt)


def recortar_a_tokens(texto: str, max_tokens: int, politica: dict | None = None) -> str:
    cpt = (politica or metodologia.politica_carga())["markdown"]["caracteres_por_token"]
    limite = int(max_tokens * cpt)
    if len(texto) <= limite:
        return texto
    corte = texto.rfind("\n", 0, limite)
    return texto[: corte if corte > limite * 0.6 else limite].rstrip() + "\n\n… [recortado por presupuesto de tokens]"


# --- Limpieza -------------------------------------------------------------------
def _normalizar(texto: str) -> str:
    texto = texto.replace("\r", "")
    texto = re.sub(r"[ \t]+", " ", texto)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


_NUM = re.compile(r"\d+")


def _indices_bordes(lineas: list[str], n: int = 2) -> list[int]:
    llenas = [i for i, l in enumerate(lineas) if l.strip()]
    return sorted(set(llenas[:n] + llenas[-n:]))


def _bordes(pagina: str, n: int = 2) -> list[str]:
    lineas = pagina.splitlines()
    return [lineas[i].strip() for i in _indices_bordes(lineas, n)]


def quitar_repetidas(paginas: list[str], umbral: float = 0.8, max_largo: int = 120) -> tuple[list[str], int]:
    """Quita encabezados y pies repetidos. Devuelve (páginas, líneas quitadas).

    - Solo mira las 2 primeras y 2 últimas líneas de cada página (algunos PDF ponen
      el pie justo después del encabezado al extraer el texto).
    - Compara ignorando números ("Página 3" = "Página 4").
    - Exige que la línea aparezca en al menos el 80 % de las páginas.
    - Conserva la PRIMERA aparición: nada se pierde del todo, solo se evita repetirlo.
    """
    if len(paginas) < 3:
        return paginas, 0
    conteo = Counter(_NUM.sub("#", l) for p in paginas for l in set(_bordes(p)))
    repetidas = {l for l, n in conteo.items() if n / len(paginas) >= umbral and len(l) <= max_largo}
    salida, quitadas, vistas = [], 0, set()
    for p in paginas:
        lineas = p.splitlines()
        quitar = set()
        for i in _indices_bordes(lineas):
            clave = _NUM.sub("#", lineas[i].strip())
            if clave in repetidas:
                if clave in vistas:
                    quitar.add(i)
                else:
                    vistas.add(clave)
        quitadas += len(quitar)
        salida.append("\n".join(l for i, l in enumerate(lineas) if i not in quitar))
    return salida, quitadas


def ajustar_encabezados(md: str, nivel_base: int = 2) -> str:
    """Desplaza los encabezados para que el nivel más alto sea `nivel_base` (## por defecto)."""
    niveles = [len(m) for m in re.findall(r"^(#{1,6}) ", md, flags=re.M)]
    if not niveles:
        return md
    delta = nivel_base - min(niveles)
    if delta <= 0:
        return md
    return re.sub(r"^(#{1,6}) ", lambda m: "#" * min(6, len(m.group(1)) + delta) + " ", md, flags=re.M)


def normalizar_markitdown(md: str, extension: str) -> str:
    """Adapta la salida de MarkItDown a la convención de ALIX (secciones '## ')."""
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)                  # imágenes sin descripción
    if extension == ".pptx":
        md = re.sub(r"^#{1,6} ", "### ", md, flags=re.M)
        md = re.sub(r"<!--\s*Slide number:\s*(\d+)\s*-->", r"## Diapositiva \1", md)
        md = re.sub(r"^### Notes:", "#### Notas", md, flags=re.M)
    else:
        md = ajustar_encabezados(md, 2)
    md = re.sub(r"<!--.*?-->", "", md, flags=re.S)
    return md


def _tabla_md(filas: list[list], encabezados: list[str]) -> str:
    def celda(v):
        if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NaT:
            return ""
        if isinstance(v, pd.Timestamp):
            v = v.date() if v == v.normalize() else v
        return str(v).replace("|", "\\|").replace("\n", " ")[:80]
    lineas = ["| " + " | ".join(celda(e) for e in encabezados) + " |",
              "|" + "---|" * len(encabezados)]
    lineas += ["| " + " | ".join(celda(v) for v in f) + " |" for f in filas]
    return "\n".join(lineas)


def perfil_hoja(nombre: str, df: pd.DataFrame, politica: dict) -> str:
    cfg = politica["markdown"]
    perfil = []
    for col in df.columns:
        s = df[col]
        vacios = f"{s.isna().mean():.0%}"
        if pd.api.types.is_numeric_dtype(s) and s.notna().any():
            resumen = f"mín {s.min():,.2f} · máx {s.max():,.2f} · prom {s.mean():,.2f}"
            tipo = "número"
        elif pd.api.types.is_datetime64_any_dtype(s) and s.notna().any():
            resumen, tipo = f"{s.min():%Y-%m-%d} a {s.max():%Y-%m-%d}", "fecha"
        else:
            top = s.dropna().astype(str).value_counts().head(cfg["max_valores_frecuentes"])
            resumen = ", ".join(f"{v} ({n})" for v, n in top.items())
            tipo = f"texto · {s.nunique()} únicos"
        perfil.append([col, tipo, vacios, resumen])

    muestra = df.head(cfg["filas_muestra_excel"])
    return "\n\n".join([
        f"## Hoja: {nombre}",
        f"Filas: {len(df)} · Columnas: {len(df.columns)}. "
        f"Las filas completas están en la base de datos (datos_tabulares) para cálculos.",
        "### Perfil de columnas",
        _tabla_md(perfil, ["Columna", "Tipo", "Vacíos", "Resumen"]),
        f"### Muestra ({len(muestra)} de {len(df)} filas)",
        _tabla_md(muestra.values.tolist(), list(df.columns)),
    ])


# --- Conversión -----------------------------------------------------------------
def a_markdown(ext: Extraccion, nombre: str, metadatos: dict | None = None,
               politica: dict | None = None) -> DocumentoMd:
    politica = politica or metodologia.politica_carga()
    meta = {"documento": nombre, "tipo": ext.tipo, "convertido": date.today().isoformat(), **(metadatos or {})}

    if ext.tipo == "pdf":
        limpias, quitadas = quitar_repetidas(ext.paginas)
        paginas = [_normalizar(p) for p in limpias]
        cuerpo = "\n\n".join(f"## Pág. {i}\n\n{p}" for i, p in enumerate(paginas, 1) if p)
        meta["paginas"] = len(ext.paginas)
        meta["paginas_sin_texto"] = sum(1 for p in paginas if not p)
        meta["lineas_encabezado_pie_quitadas"] = quitadas
        meta["conversor"] = "alix-pdf"
    elif ext.tipo in ("excel", "csv"):
        cuerpo = "\n\n".join(perfil_hoja(n, df, politica) for n, df in ext.hojas.items())
        meta["hojas"] = {n: len(df) for n, df in ext.hojas.items()}
        meta["conversor"] = "alix-perfil-tabular"
    elif ext.tipo == "markitdown":
        cuerpo = _normalizar(ext.texto)
        if not cuerpo.lstrip().startswith("## "):
            cuerpo = f"## Contenido\n\n{cuerpo}"
        meta["conversor"] = "markitdown"
    else:
        cuerpo = ajustar_encabezados(_normalizar(ext.texto), 2)
        if not cuerpo.startswith("## "):
            cuerpo = f"## Contenido\n\n{cuerpo}"

    secciones = re.findall(r"^##+ .+$", cuerpo, flags=re.M)
    tokens_cuerpo = estimar_tokens(cuerpo, politica)
    meta["tokens_estimados"] = tokens_cuerpo

    encabezado = "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False) + "---\n\n"
    markdown = f"{encabezado}# {nombre}\n\n{cuerpo}\n"

    # Ficha: metadatos + estructura + extracto, dentro de max_tokens_ficha
    estructura = "\n".join(f"- {s.lstrip('#').strip()}" for s in secciones[:40])
    if len(secciones) > 40:
        estructura += f"\n- … y {len(secciones) - 40} secciones más"
    base = f"{encabezado}# Ficha: {nombre}\n\n## Estructura\n{estructura or '- (sin secciones)'}\n\n## Extracto\n"
    restante = max(200, politica["markdown"]["max_tokens_ficha"] - estimar_tokens(base, politica))
    ficha = base + recortar_a_tokens(cuerpo, restante, politica) + "\n"

    return DocumentoMd(markdown, ficha, tokens_cuerpo, estimar_tokens(ficha, politica), secciones)


def dividir_secciones(markdown: str) -> list[tuple[str, str]]:
    """[(titulo_seccion, texto)] a partir de los encabezados '## ' del .md (sin el frontmatter)."""
    cuerpo = re.sub(r"^---\n.*?\n---\n", "", markdown, count=1, flags=re.S)
    partes = re.split(r"(?m)^(## .+)$", cuerpo)
    salida = []
    for i in range(1, len(partes), 2):
        salida.append((partes[i][3:].strip(), (partes[i] + "\n" + partes[i + 1]).strip()))
    if not salida and cuerpo.strip():
        salida.append(("documento", cuerpo.strip()))
    return salida
