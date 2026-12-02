"""Valor estimado de un caso de uso (spec 001, REQ-5.2, 5.3). Siempre orientativo."""
from app import metodologia

FORMULA = ("horas_ahorradas_mes = horas_tarea_mes × porcentaje_ahorro; "
           "valor_mes = horas_ahorradas_mes × costo_hora")


def estimar(caso: dict, tamano: str, catalogo: dict | None = None) -> dict:
    """Con valores de referencia del catálogo por tamaño (D6: no se piden al usuario)."""
    catalogo = catalogo or metodologia.catalogo_casos()
    horas_tarea = caso["ahorro"]["horas_tarea_mes"][tamano]
    porcentaje = caso["ahorro"]["porcentaje"]
    costo_hora = catalogo["costo_hora_cop"][tamano]
    margen = catalogo["seleccion"]["margen_valor"]

    horas = round(horas_tarea * porcentaje, 1)
    valor = round(horas * costo_hora)
    return {
        "horas_ahorradas_mes": horas,
        "valor_mes_cop": valor,
        "rango_cop": {"minimo": round(valor * (1 - margen)), "maximo": round(valor * (1 + margen))},
        "formula": FORMULA,
        "supuestos": {"horas_tarea_mes": horas_tarea, "porcentaje_ahorro": porcentaje,
                      "costo_hora_cop": costo_hora, "tamano": tamano},
        "orientativo": True,
    }
