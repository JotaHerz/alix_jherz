"""Gráficos del informe en SVG propio (sin librerías): radar por dimensión y matriz impacto/esfuerzo."""
import math
from html import escape

from app import metodologia

ACENTO = "#0a62d8"
LINEA = "#d3deec"
TEXTO = "#0b1626"
SUAVE = "#4f6480"


def _f(x: float) -> str:
    return f"{x:.1f}"


def decimal(x: float, digitos: int = 1) -> str:
    """1.5 → "1,5" (coma decimal, como se escribe en Colombia)."""
    return f"{x:.{digitos}f}".replace(".", ",")


def radar(dimensiones: list[dict], ancho: int = 560, alto: int = 330) -> str:
    """Radar de N ejes (escala 1–5). `dimensiones`: [{nombre, puntaje}] en el orden de la rúbrica.
    El lienzo es más ancho que alto para que quepan las etiquetas de los lados."""
    cx, cy, r = ancho / 2, alto / 2, alto / 2 - 45
    n = len(dimensiones)

    def punto(i: int, valor: float) -> tuple[float, float]:
        angulo = -math.pi / 2 + 2 * math.pi * i / n
        return cx + r * valor / 5 * math.cos(angulo), cy + r * valor / 5 * math.sin(angulo)

    partes = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ancho} {alto}" '
              f'width="{ancho}" height="{alto}" role="img" aria-label="Radar de madurez por dimensión">']
    for nivel in range(1, 6):                                   # anillos 1..5
        anillo = " ".join(f"{_f(x)},{_f(y)}" for x, y in (punto(i, nivel) for i in range(n)))
        partes.append(f'<polygon points="{anillo}" fill="none" stroke="{LINEA}" stroke-width="1"/>')
    for i, d in enumerate(dimensiones):                         # ejes y etiquetas
        x, y = punto(i, 5)
        partes.append(f'<line x1="{_f(cx)}" y1="{_f(cy)}" x2="{_f(x)}" y2="{_f(y)}" stroke="{LINEA}"/>')
        lx, ly = punto(i, 5.5)
        ancla = "middle" if abs(lx - cx) < 8 else ("start" if lx > cx else "end")
        ly += 3 if abs(lx - cx) >= 8 else (-4 if ly < cy else 10)
        partes.append(f'<text x="{_f(lx)}" y="{_f(ly)}" text-anchor="{ancla}" font-size="9" fill="{SUAVE}">'
                      f'{escape(d["nombre"])} ({decimal(d["puntaje"])})</text>')
    figura = " ".join(f"{_f(x)},{_f(y)}" for x, y in (punto(i, d["puntaje"]) for i, d in enumerate(dimensiones)))
    partes.append(f'<polygon points="{figura}" fill="{ACENTO}" fill-opacity="0.18" stroke="{ACENTO}" stroke-width="2"/>')
    partes.append("</svg>")
    return "".join(partes)


def matriz(casos: list[dict], ancho: int = 420, alto: int = 300) -> str:
    """Matriz impacto (y) / esfuerzo (x), escala 1–5, con los cortes de rubricas/priorizacion.yaml.
    Cada caso es un punto numerado en el orden del informe."""
    u = metodologia.rubrica_priorizacion()["cuadrantes"]
    m = {"izq": 40, "der": 15, "arr": 15, "aba": 40}
    w, h = ancho - m["izq"] - m["der"], alto - m["arr"] - m["aba"]

    def x(esfuerzo: float) -> float:
        return m["izq"] + (esfuerzo - 0.5) / 5 * w

    def y(impacto: float) -> float:
        return m["arr"] + (5.5 - impacto) / 5 * h

    corte_x, corte_y = x(u["umbral_esfuerzo"] + 0.5), y(u["umbral_valor"] - 0.5)   # alto esfuerzo: > umbral
    partes = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ancho} {alto}" width="{ancho}" '
              f'height="{alto}" role="img" aria-label="Matriz impacto y esfuerzo">',
              f'<rect x="{m["izq"]}" y="{m["arr"]}" width="{w}" height="{h}" fill="none" stroke="{LINEA}"/>',
              f'<line x1="{_f(corte_x)}" y1="{m["arr"]}" x2="{_f(corte_x)}" y2="{m["arr"] + h}" stroke="{LINEA}" stroke-dasharray="4 3"/>',
              f'<line x1="{m["izq"]}" y1="{_f(corte_y)}" x2="{m["izq"] + w}" y2="{_f(corte_y)}" stroke="{LINEA}" stroke-dasharray="4 3"/>']
    for texto, tx, ty, ancla in (("Victorias rápidas", m["izq"] + 6, m["arr"] + 14, "start"),
                                 ("Proyectos estratégicos", m["izq"] + w - 6, m["arr"] + 14, "end"),
                                 ("Mejoras menores", m["izq"] + 6, m["arr"] + h - 6, "start"),
                                 ("Posponer", m["izq"] + w - 6, m["arr"] + h - 6, "end")):
        partes.append(f'<text x="{tx}" y="{ty}" text-anchor="{ancla}" font-size="10" fill="{SUAVE}">{texto}</text>')
    partes.append(f'<text x="{m["izq"] + w / 2}" y="{alto - 8}" text-anchor="middle" font-size="10" fill="{TEXTO}">'
                  f'Esfuerzo →</text>')
    partes.append(f'<text x="12" y="{m["arr"] + h / 2}" text-anchor="middle" font-size="10" fill="{TEXTO}" '
                  f'transform="rotate(-90 12 {m["arr"] + h / 2})">Impacto →</text>')
    por_celda: dict[tuple, list[int]] = {}
    for i, caso in enumerate(casos, 1):
        por_celda.setdefault((caso["esfuerzo"], caso["impacto"]), []).append(i)
    posicion = {}
    for (esfuerzo, impacto), numeros in por_celda.items():   # misma celda: en fila, centrados, sin taparse
        for k, i in enumerate(numeros):
            posicion[i] = (x(esfuerzo) + (k - (len(numeros) - 1) / 2) * 21, y(impacto))
    for i in range(1, len(casos) + 1):
        cx, cy = posicion[i]
        partes.append(f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="9" fill="{ACENTO}"/>'
                      f'<text x="{_f(cx)}" y="{_f(cy + 3.5)}" text-anchor="middle" font-size="10" '
                      f'font-weight="700" fill="#ffffff">{i}</text>')
    partes.append("</svg>")
    return "".join(partes)
