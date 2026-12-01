"""Puntuación de la encuesta de madurez digital."""
from dataclasses import dataclass

from app import metodologia


@dataclass
class ResultadoDimension:
    dimension: str
    nombre: str
    puntaje: float          # promedio 1–5
    nivel: int              # 1–5 redondeado hacia abajo
    respondidas: int
    total: int


def preguntas_escala(encuesta: dict) -> list[dict]:
    return [p for s in encuesta["secciones"] for p in s["preguntas"] if p["tipo"] == "escala"]


def faltantes(respuestas: dict[str, int | str], encuesta: dict | None = None) -> list[str]:
    encuesta = encuesta or metodologia.encuesta()
    todas = [p["id"] for s in encuesta["secciones"] for p in s["preguntas"]]
    return [pid for pid in todas if pid not in respuestas or respuestas[pid] in ("", None)]


def puntuar(respuestas: dict[str, int | str], encuesta: dict | None = None,
            rubrica: dict | None = None) -> dict:
    """Devuelve puntaje por dimensión y un índice global ponderado (1–5)."""
    encuesta = encuesta or metodologia.encuesta()
    rubrica = rubrica or metodologia.rubrica_madurez()

    por_dim: dict[str, list[int]] = {d: [] for d in rubrica["dimensiones"]}
    totales: dict[str, int] = {d: 0 for d in rubrica["dimensiones"]}
    for p in preguntas_escala(encuesta):
        dim = p["dimension"]
        totales[dim] += 1
        valor = respuestas.get(p["id"])
        if valor in (None, ""):
            continue
        valor = int(valor)
        if not 1 <= valor <= 5:
            raise ValueError(f"Respuesta fuera de escala en {p['id']}: {valor}")
        por_dim[dim].append(valor)

    resultados = []
    suma_ponderada = suma_pesos = 0.0
    for dim, valores in por_dim.items():
        if not valores:
            continue
        promedio = round(sum(valores) / len(valores), 2)
        peso = rubrica["dimensiones"][dim].get("peso", 1.0)
        suma_ponderada += promedio * peso
        suma_pesos += peso
        resultados.append(ResultadoDimension(
            dimension=dim,
            nombre=rubrica["dimensiones"][dim]["nombre"],
            puntaje=promedio,
            nivel=int(promedio),
            respondidas=len(valores),
            total=totales[dim],
        ))

    indice = round(suma_ponderada / suma_pesos, 2) if suma_pesos else None
    return {
        "indice_global": indice,
        "nivel_global": int(indice) if indice else None,
        "descripcion_nivel": rubrica["niveles"].get(int(indice)) if indice else None,
        "dimensiones": [r.__dict__ for r in sorted(resultados, key=lambda r: r.puntaje)],
        "completa": not faltantes(respuestas, encuesta),
    }
