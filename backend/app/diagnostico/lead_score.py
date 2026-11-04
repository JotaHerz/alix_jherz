"""Lead score del diagnóstico público (spec REQ-7.1, plan §5): interno, nunca se muestra al prospecto.

Con Decimal, porque el resultado se guarda y debe coincidir entre corridas (REQ-5.5).
"""
from decimal import ROUND_HALF_UP, Decimal

from app import metodologia
from app.diagnostico.casos_uso import ids_opciones

PREGUNTAS = {"tamano": "ctx_tamano", "rol": "ctx_rol", "plazo": "ctx_plazo"}
PESOS = {*PREGUNTAS, "madurez", "correo_verificado"}
SUMA_PESOS = 100


def _puntos(peso: int, factor: float) -> Decimal:
    return peso * Decimal(str(factor))


def calcular_lead_score(respuestas: dict, nivel: int, correo_verificado: bool = False,
                        politica: dict | None = None) -> int:
    """Redondea antes de sumar el correo: verificar debe sumar exactamente su peso."""
    politica = politica or metodologia.politica_lead_score()
    pesos, factores = politica["pesos"], politica["factores"]
    puntos = sum(_puntos(pesos[c], factores[c][respuestas[p]]) for c, p in PREGUNTAS.items())
    puntos += _puntos(pesos["madurez"], factores["madurez"][nivel])
    base = int(puntos.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return lead_score_actual(base, pesos["correo_verificado"], correo_verificado)


def lead_score_actual(inicial: int, peso_guardado: int, correo_verificado: bool) -> int:
    """Parte de lo guardado con el diagnóstico: repetir no acumula y un YAML nuevo no altera el resultado."""
    return inicial + peso_guardado if correo_verificado else inicial


def _errores_pesos(pesos: dict) -> list[str]:
    errores = []
    if set(pesos) != PESOS:
        errores.append(f"pesos debe traer {sorted(PESOS)}")
    if not all(type(p) is int and p >= 0 for p in pesos.values()):
        errores.append("pesos debe traer enteros mayores o iguales a 0")
    elif sum(pesos.values()) != SUMA_PESOS:
        errores.append(f"los pesos suman {sum(pesos.values())}, no {SUMA_PESOS}")
    return errores


def _errores_factores(criterio: str, factores: dict, esperadas: set) -> list[str]:
    errores = []
    if set(factores) != esperadas:
        errores.append(f"factores.{criterio} no coincide con las opciones: {sorted(map(str, esperadas))}")
    for opcion, factor in factores.items():
        if type(factor) not in (int, float) or not 0 <= factor <= 1:
            errores.append(f"factores.{criterio}.{opcion} debe estar entre 0 y 1")
    return errores


def validar_politica(politica: dict, encuesta: dict | None = None) -> list[str]:
    encuesta = encuesta or metodologia.encuesta()
    factores = politica.get("factores") or {}
    esperadas = {c: ids_opciones(encuesta, p) for c, p in PREGUNTAS.items()}
    esperadas["madurez"] = set(metodologia.rubrica_madurez()["niveles"])
    errores = _errores_pesos(politica.get("pesos") or {})
    for criterio, opciones in esperadas.items():
        errores += _errores_factores(criterio, factores.get(criterio) or {}, opciones)
    return errores
