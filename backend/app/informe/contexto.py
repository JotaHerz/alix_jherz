"""Arma lo que ve el informe a partir del diagnóstico guardado (spec REQ-5.1, 5.7).

Lista explícita de campos: la plantilla nunca recibe el resultado completo, así que el lead score, `versiones` y la
recomendación de plan no pueden aparecer por accidente. Solo depende de sus argumentos, sin reloj ni base de datos.
"""
from datetime import date

from app import metodologia
from app.informe.radar import radar_svg

MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre",
         "diciembre")
ESCALA_MAXIMA = 5
DIAS_HOJA_DE_RUTA = (30, 60, 90)


def formato_pesos(valor: int) -> str:
    return f"${valor:,}".replace(",", ".")


def _numero(valor: float) -> str:
    """42.0 → 42 y 2.5 → 2,5."""
    return f"{valor:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _porcentaje(fraccion: float) -> str:
    return f"{_numero(round(fraccion * 100, 2))} %"


def _fecha(fecha: date | None) -> str | None:
    return f"{fecha.day} de {MESES[fecha.month - 1]} de {fecha.year}" if fecha else None


def _descripcion_nivel(nivel: int) -> str:
    texto = metodologia.rubrica_madurez()["niveles"][nivel].split(" — ", 1)[-1]
    return texto[:1].upper() + texto[1:]


def _dimension(d: dict) -> dict:
    return {"nombre": d["nombre"], "puntaje": _numero(d["puntaje"]), "brecha": _numero(ESCALA_MAXIMA - d["puntaje"]),
            "avance_pct": round(d["puntaje"] / ESCALA_MAXIMA * 100)}


def _bloqueante(b: dict, etiquetas: dict) -> dict:
    return {"nombre": b["nombre"], "nivel": etiquetas[b["nivel"]], "explicacion": b["explicacion"]}


def _cuadrantes(matriz: list[dict], etiquetas: dict) -> dict:
    return {clave: {**etiqueta, "clave": clave,
                    "casos": [{"nombre": m["nombre"], "impacto": m["valor"], "esfuerzo": m["esfuerzo"]}
                              for m in matriz if m["cuadrante"] == clave]}
            for clave, etiqueta in etiquetas.items()}


def _valor(valor: dict, nombre: str, sin_ahorro: str) -> dict:
    supuestos = valor["supuestos"]
    tiene_ahorro = valor["valor_mes"] > 0
    return {
        "nombre": nombre,
        "rotulo": valor["rotulo"],
        "tiene_ahorro": tiene_ahorro,
        "sin_ahorro": sin_ahorro,
        "minimo": formato_pesos(valor["rango_mes"]["minimo"]),
        "maximo": formato_pesos(valor["rango_mes"]["maximo"]),
        "moneda": supuestos["moneda"],
        "horas_tarea": _numero(supuestos["horas_tarea_mes"]),
        "porcentaje": _porcentaje(supuestos["porcentaje_ahorro"]),
        "horas_ahorradas": _numero(valor["horas_ahorradas_mes"]),
        "costo_hora": formato_pesos(supuestos["costo_hora"]),
        "valor_mes": formato_pesos(valor["valor_mes"]),
    }


def armar_contexto(resultado: dict, organizacion: str | None = None, fecha: date | None = None,
                   url_agenda: str | None = None) -> dict:
    catalogo = metodologia.catalogo_informe()
    nombres = {c["id"]: c["nombre"] for c in resultado["casos_uso"]}
    valores = resultado["valor_estimado"]
    return {
        "organizacion": organizacion,
        "fecha": _fecha(fecha),
        "indice": resultado["indice"],
        "nivel": resultado["nivel"],
        "nombre_nivel": resultado["nombre_nivel"],
        "descripcion_nivel": _descripcion_nivel(resultado["nivel"]),
        "radar": radar_svg(resultado["dimensiones"]),
        "fortalezas": [_dimension(d) for d in resultado["fortalezas"]],
        "brechas": [_dimension(d) for d in resultado["brechas"]],
        "bloqueantes": [_bloqueante(b, catalogo["niveles_bloqueante"]) for b in resultado["bloqueantes"]],
        "mensaje_bloqueantes": resultado["mensaje_bloqueantes"],
        "casos": [{"nombre": c["nombre"], "descripcion": c["descripcion"]} for c in resultado["casos_uso"]],
        "cuadrantes": _cuadrantes(resultado["matriz"], catalogo["cuadrantes"]),
        "valores": [_valor(v, nombres[v["caso"]], catalogo["sin_ahorro"]) for v in valores],
        "rotulo_valor": valores[0]["rotulo"] if valores else None,
        "formula": valores[0]["formula"] if valores else None,
        "aviso_valor": valores[0]["aviso"] if valores else None,
        "riesgos": [{"titulo": r["titulo"], "pregunta": r["pregunta"]} for r in catalogo["checklist_riesgos"]],
        "hoja_de_ruta": [{"dias": d, "texto": catalogo["hoja_de_ruta"][resultado["nivel"]][d]} for d in DIAS_HOJA_DE_RUTA],
        "llamado": catalogo["llamado"],
        "url_agenda": url_agenda,
    }
