"""Valor estimado de un caso de uso (spec REQ-5.2 y 5.3): siempre orientativo, nunca una promesa.

Con Decimal, porque el resultado se guarda y debe coincidir entre corridas (REQ-5.5): 8 × 0.7 en binario da 5.6000000000000005.
"""
from decimal import ROUND_HALF_UP, Decimal

from app import metodologia

MONEDA = "COP"


def _pesos(valor: Decimal) -> int:
    return int(valor.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def estimar_valor(caso: dict, tamano: str, catalogo: dict | None = None) -> dict:
    catalogo = catalogo or metodologia.catalogo_casos_uso()
    seleccion = catalogo["seleccion"]
    horas_tarea = caso["ahorro"]["horas_tarea_mes"][tamano]
    porcentaje = caso["ahorro"]["porcentaje"]
    costo_hora = catalogo["costo_hora_cop"][tamano]

    horas_ahorradas = Decimal(str(horas_tarea)) * Decimal(str(porcentaje))
    valor_mes = horas_ahorradas * Decimal(str(costo_hora))
    rango = Decimal(str(seleccion["rango_valor"]))
    return {
        "caso": caso["id"],
        "horas_ahorradas_mes": float(horas_ahorradas),
        "valor_mes": _pesos(valor_mes),
        "rango_mes": {"minimo": _pesos(valor_mes * (1 - rango)), "maximo": _pesos(valor_mes * (1 + rango))},
        "formula": seleccion["formula_valor"],
        "supuestos": {"tamano": tamano, "horas_tarea_mes": horas_tarea, "porcentaje_ahorro": porcentaje,
                      "costo_hora": costo_hora, "moneda": MONEDA},
        "rotulo": seleccion["rotulo_valor"],
        "aviso": seleccion["aviso_valor"],
    }
