"""Priorización de iniciativas según metodologia/rubricas/priorizacion.yaml."""
from app import metodologia

CUADRANTES = {
    (True, False): "victoria_rapida",
    (True, True): "proyecto_estrategico",
    (False, False): "mejora_menor",
    (False, True): "posponer",
}
OLA_POR_CUADRANTE = {"victoria_rapida": 1, "proyecto_estrategico": 2, "mejora_menor": 3, "posponer": None}


def puntaje(iniciativa: dict, rubrica: dict | None = None) -> float:
    """0–100. Criterios positivos suman, negativos (esfuerzo, riesgo) se invierten."""
    rubrica = rubrica or metodologia.rubrica_priorizacion()
    total = 0.0
    for criterio, cfg in rubrica["criterios"].items():
        valor = float(iniciativa[criterio])
        if not 1 <= valor <= 5:
            raise ValueError(f"{criterio} debe estar entre 1 y 5")
        normalizado = (valor - 1) / 4
        if cfg["sentido"] == "negativo":
            normalizado = 1 - normalizado
        total += cfg["peso"] * normalizado
    return round(total * 100, 1)


def cuadrante(iniciativa: dict, rubrica: dict | None = None) -> str:
    rubrica = rubrica or metodologia.rubrica_priorizacion()
    u = rubrica["cuadrantes"]
    alto_valor = iniciativa["valor"] >= u["umbral_valor"]
    alto_esfuerzo = iniciativa["esfuerzo"] > u["umbral_esfuerzo"]
    return CUADRANTES[(alto_valor, alto_esfuerzo)]


def priorizar(iniciativas: list[dict], rubrica: dict | None = None) -> list[dict]:
    """Devuelve las iniciativas con puntaje, cuadrante y ola, ordenadas por ola y puntaje."""
    salida = []
    for ini in iniciativas:
        c = cuadrante(ini, rubrica)
        salida.append({**ini, "puntaje": puntaje(ini, rubrica), "cuadrante": c,
                       "ola": OLA_POR_CUADRANTE[c]})
    return sorted(salida, key=lambda i: (i["ola"] is None, i["ola"] or 99, -i["puntaje"]))
