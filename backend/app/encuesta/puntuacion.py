"""Puntuación de la encuesta de madurez digital."""
import json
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


def _preguntas(encuesta: dict) -> list[dict]:
    return [p for s in encuesta["secciones"] for p in s["preguntas"]]


def faltantes(respuestas: dict[str, int | str | list[str]], encuesta: dict | None = None) -> list[str]:
    """Preguntas obligatorias sin responder. Una pregunta es obligatoria salvo `obligatoria: false`."""
    encuesta = encuesta or metodologia.encuesta()
    obligatorias = [p["id"] for p in _preguntas(encuesta) if p.get("obligatoria", True)]
    return [pid for pid in obligatorias if pid not in respuestas or respuestas[pid] in ("", None, [])]


def _pregunta_publica(pregunta: dict) -> dict:
    salida = {k: v for k, v in pregunta.items() if k != "publica"}
    if "opciones" in pregunta:
        salida["opciones"] = [{k: v for k, v in o.items() if k != "rutas"} if isinstance(o, dict) else o
                              for o in pregunta["opciones"]]
    return salida


def encuesta_publica(encuesta: dict | None = None) -> dict:
    """Copia sin preguntas `publica: false` ni campos internos (`rutas` de cada opción)."""
    encuesta = encuesta or metodologia.encuesta()
    secciones = []
    for seccion in encuesta["secciones"]:
        preguntas = [_pregunta_publica(p) for p in seccion["preguntas"] if p.get("publica", True)]
        if preguntas:
            secciones.append({**seccion, "preguntas": preguntas})
    return {**encuesta, "secciones": secciones}


def serializar_respuesta(valor: int | str | list[str]) -> str:
    """Texto para `respuestas_encuesta.valor`. Las respuestas múltiples se guardan como JSON."""
    return json.dumps(valor, ensure_ascii=False) if isinstance(valor, list) else str(valor)


def leer_respuesta(pregunta_id: str, texto: str, encuesta: dict | None = None) -> str | list[str]:
    """Inverso de serializar_respuesta. Decide el tipo de la pregunta, no la forma del texto:
    un texto libre que parezca JSON sigue siendo texto."""
    encuesta = encuesta or metodologia.encuesta()
    multiple = any(p["id"] == pregunta_id and p["tipo"] == "multiple" for p in _preguntas(encuesta))
    return json.loads(texto) if multiple else texto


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
