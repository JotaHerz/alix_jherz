"""Cálculo de avance de KPIs y valor entregado."""


def avance_hacia_meta(linea_base: float, meta: float, actual: float) -> float | None:
    """Porcentaje del camino recorrido de la línea base a la meta (puede pasar de 100).

    Funciona para KPIs que deben subir (meta > base) o bajar (meta < base).
    """
    if meta == linea_base:
        return None
    return round((actual - linea_base) / (meta - linea_base) * 100, 1)


def estado_kpi(avance: float | None) -> str:
    if avance is None:
        return "sin_meta"
    if avance >= 100:
        return "meta_cumplida"
    if avance >= 60:
        return "en_curso"
    if avance > 0:
        return "en_riesgo"
    return "sin_avance"


def resumen_valor(kpis: list[dict]) -> dict:
    """kpis: [{nombre, linea_base, meta, actual, ...}] -> resumen para el tablero."""
    filas = []
    for k in kpis:
        if k.get("actual") is None:
            filas.append({**k, "avance": None, "estado": "sin_medicion"})
            continue
        av = avance_hacia_meta(k["linea_base"], k["meta"], k["actual"])
        filas.append({**k, "avance": av, "estado": estado_kpi(av)})
    medidos = [f for f in filas if f["avance"] is not None]
    return {
        "kpis": filas,
        "avance_promedio": round(sum(f["avance"] for f in medidos) / len(medidos), 1) if medidos else None,
        "metas_cumplidas": sum(f["estado"] == "meta_cumplida" for f in filas),
        "en_riesgo": sum(f["estado"] in ("en_riesgo", "sin_avance") for f in filas),
    }
