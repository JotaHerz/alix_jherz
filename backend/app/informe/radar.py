"""Radar del informe como SVG en línea (spec REQ-5.1a). Puro y determinista: sin librerías de gráficos ni recursos externos."""
import math
import textwrap

from markupsafe import Markup, escape

ANCHO, ALTO = 560, 400
CENTRO_X, CENTRO_Y = ANCHO / 2, ALTO / 2
RADIO = 125
ESCALA_MAXIMA = 5
SEPARACION_ETIQUETA = 16
CARACTERES_POR_LINEA = 22
ALTO_LINEA = 13

FUENTE = "Inter, DejaVu Sans, sans-serif"
COLOR_REJILLA = "#d5dbe3"
COLOR_SERIE = "#0b7285"
COLOR_TEXTO = "#1b2430"


def _punto(indice: int, total: int, radio: float) -> tuple[float, float]:
    angulo = -math.pi / 2 + indice * 2 * math.pi / total
    return round(CENTRO_X + radio * math.cos(angulo), 1), round(CENTRO_Y + radio * math.sin(angulo), 1)


def _poligono(puntos: list[tuple[float, float]]) -> str:
    return " ".join(f"{x},{y}" for x, y in puntos)


def _ancla(x: float) -> str:
    if abs(x - CENTRO_X) < 1:
        return "middle"
    return "start" if x > CENTRO_X else "end"


def _etiqueta(indice: int, total: int, nombre: str, puntaje: float) -> str:
    x, y = _punto(indice, total, RADIO + SEPARACION_ETIQUETA)
    lineas = textwrap.wrap(nombre, CARACTERES_POR_LINEA)
    # Arriba crece hacia arriba y abajo hacia abajo, para no pisar el gráfico.
    alto = ALTO_LINEA * len(lineas)
    inicio = y - alto if y < CENTRO_Y - RADIO / 2 else y + ALTO_LINEA if y > CENTRO_Y + RADIO / 2 else y - alto / 2 + ALTO_LINEA / 2
    partes = [f'<text x="{x}" y="{round(inicio + i * ALTO_LINEA, 1)}" text-anchor="{_ancla(x)}" font-family="{FUENTE}" '
              f'font-size="10.5" fill="{COLOR_TEXTO}">{escape(linea)}</text>' for i, linea in enumerate(lineas)]
    valor = f"{puntaje:.1f}".replace(".", ",")
    partes.append(f'<text x="{x}" y="{round(inicio + len(lineas) * ALTO_LINEA, 1)}" text-anchor="{_ancla(x)}" font-family="{FUENTE}" '
                  f'font-size="10.5" font-weight="700" fill="{COLOR_SERIE}">{valor}</text>')
    return "".join(partes)


def radar_svg(dimensiones: list[dict]) -> Markup:
    total = len(dimensiones)
    descripcion = ", ".join(f'{d["nombre"]}: {d["puntaje"]}' for d in dimensiones)
    partes = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ANCHO} {ALTO}" role="img">',
              f"<title>Puntaje por dimensión, de 1 a 5. {escape(descripcion)}</title>"]
    for anillo in range(1, ESCALA_MAXIMA + 1):
        puntos = [_punto(i, total, RADIO * anillo / ESCALA_MAXIMA) for i in range(total)]
        partes.append(f'<polygon points="{_poligono(puntos)}" fill="none" stroke="{COLOR_REJILLA}" stroke-width="0.8"/>')
    for i in range(total):
        x, y = _punto(i, total, RADIO)
        partes.append(f'<line data-eje="{i}" x1="{CENTRO_X}" y1="{CENTRO_Y}" x2="{x}" y2="{y}" stroke="{COLOR_REJILLA}" stroke-width="0.8"/>')
    vertices = [_punto(i, total, RADIO * d["puntaje"] / ESCALA_MAXIMA) for i, d in enumerate(dimensiones)]
    partes.append(f'<polygon data-serie="puntajes" points="{_poligono(vertices)}" fill="{COLOR_SERIE}" fill-opacity="0.22" '
                  f'stroke="{COLOR_SERIE}" stroke-width="1.8"/>')
    partes.extend(f'<circle cx="{x}" cy="{y}" r="2.6" fill="{COLOR_SERIE}"/>' for x, y in vertices)
    partes.extend(_etiqueta(i, total, d["nombre"], d["puntaje"]) for i, d in enumerate(dimensiones))
    partes.append("</svg>")
    return Markup("".join(partes))
