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


Respuesta = int | str | list[str]


def preguntas(encuesta: dict) -> dict[str, dict]:
    """Todas las preguntas por id, en el orden de la encuesta."""
    return {p["id"]: p for s in encuesta["secciones"] for p in s["preguntas"]}


def preguntas_escala(encuesta: dict) -> list[dict]:
    return [p for p in preguntas(encuesta).values() if p["tipo"] == "escala"]


def obligatoria(pregunta: dict) -> bool:
    return pregunta.get("obligatoria", True)


def como_lista(valor: Respuesta | None) -> list[str]:
    """Una respuesta `multiple` como lista (acepta un valor suelto)."""
    if valor in (None, ""):
        return []
    return [str(v) for v in valor] if isinstance(valor, (list, tuple)) else [str(valor)]


def faltantes(respuestas: dict[str, Respuesta], encuesta: dict | None = None) -> list[str]:
    """Preguntas obligatorias sin responder. Una `multiple` con mínimo 0 se responde con []."""
    encuesta = encuesta or metodologia.encuesta()
    return [pid for pid, p in preguntas(encuesta).items()
            if obligatoria(p) and (pid not in respuestas or respuestas[pid] in ("", None))]


def _error(p: dict, valor: Respuesta) -> str | None:
    tipo = p["tipo"]
    if tipo == "escala":
        try:
            ok = 1 <= int(valor) <= 5
        except (TypeError, ValueError):
            ok = False
        return None if ok else "Debe ser un número de 1 a 5."
    if tipo == "seleccion":
        return None if valor in p["opciones"] else "Elija una de las opciones."
    if tipo == "multiple":
        elegidas = como_lista(valor)
        if not set(elegidas) <= set(p["opciones"]) or len(set(elegidas)) != len(elegidas):
            return "Elija solo opciones de la lista, sin repetir."
        if not p.get("min", 0) <= len(elegidas) <= p.get("max", len(p["opciones"])):
            return f"Elija entre {p.get('min', 0)} y {p.get('max', len(p['opciones']))} opciones."
        return None
    if tipo == "texto":
        maximo = p.get("max_caracteres")
        return f"Máximo {maximo} caracteres." if maximo and len(str(valor)) > maximo else None
    return None


def validar(respuestas: dict[str, Respuesta], encuesta: dict | None = None) -> dict[str, str]:
    """Errores por pregunta (REQ-2.6). No revisa faltantes: para eso está `faltantes`."""
    encuesta = encuesta or metodologia.encuesta()
    por_id = preguntas(encuesta)
    errores = {}
    for pid, valor in respuestas.items():
        if pid not in por_id:
            errores[pid] = "La pregunta no existe en la encuesta."
        elif valor not in ("", None) and (error := _error(por_id[pid], valor)):
            errores[pid] = error
    return errores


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
