"""Lead score interno (spec 001, REQ-7.1). Nunca se muestra al prospecto.

lead_score = Σ peso × valor de la opción elegida; pesos y valores en politicas/lead_score.yaml.
"""
import math

from app import metodologia
from app.encuesta.puntuacion import preguntas


def _redondear(x: float) -> int:
    """Redondeo hacia arriba en .5 (round() de Python redondea al par: 22.5 → 22)."""
    return math.floor(round(x, 6) + 0.5)


def calcular(contexto: dict, nivel: int, politica: dict | None = None) -> dict:
    """`contexto`: respuestas ctx_* (validadas por el motor). `nivel`: nivel global 1–5."""
    politica = politica or metodologia.lead_score()
    detalle = {}
    for nombre, f in politica["factores"].items():
        clave = nivel if f.get("nivel") else contexto.get(f["pregunta"])
        detalle[nombre] = round(f["peso"] * f["valores"].get(clave, 0), 2)
    return {"puntaje": _redondear(sum(detalle.values())), "detalle": detalle,
            "version": politica["version"]}


def validar_politica(politica: dict, encuesta: dict | None = None) -> list[str]:
    """Errores de la política ([] si es válida): pesos que suman 100, valores 0–1 y
    un valor para cada opción de la pregunta (o para cada nivel 1–5)."""
    por_id = preguntas(encuesta or metodologia.encuesta())
    factores = politica.get("factores", {})
    errores = []
    total = sum(f.get("peso", 0) for f in factores.values())
    if total != 100:
        errores.append(f"Los pesos suman {total}, no 100.")
    for nombre, f in factores.items():
        valores = f.get("valores", {})
        if f.get("nivel"):
            esperadas = list(range(1, 6))
            etiqueta = "nivel {}"
        elif f.get("pregunta") in por_id:
            esperadas = por_id[f["pregunta"]]["opciones"]
            etiqueta = "{}"
        else:
            errores.append(f"{nombre}: la pregunta {f.get('pregunta')} no existe en la encuesta.")
            continue
        errores += [f"{nombre}: falta el valor de {etiqueta.format(o)}." for o in esperadas if o not in valores]
        errores += [f"{nombre}: el valor de {k} debe estar entre 0 y 1." for k, v in valores.items()
                    if not isinstance(v, (int, float)) or not 0 <= v <= 1]
    return errores
