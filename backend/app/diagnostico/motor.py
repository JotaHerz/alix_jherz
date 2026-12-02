"""Motor del diagnóstico público (spec 001, T03): puro y determinístico.

respuestas → validación → puntuación y rutas (código de ALIX) → índice 0–100, nivel,
radar, fortalezas, brechas, 3 bloqueantes y versión del motor.
Casos de uso, valor y lead score llegan en T04/T05.
"""
from app import metodologia
from app.diagnostico import versiones
from app.encuesta.puntuacion import faltantes, validar
from app.rutas.criticidad import desde_respuestas

N_FORTALEZAS = 2
N_BLOQUEANTES = 3


class ErrorValidacion(ValueError):
    """Respuestas inválidas o incompletas. `errores`: pregunta → motivo (T08 responde 422)."""

    def __init__(self, errores: dict[str, str]):
        super().__init__(f"Respuestas inválidas: {', '.join(sorted(errores))}")
        self.errores = errores


def _validar(respuestas: dict) -> None:
    errores = {pid: "Pregunta obligatoria." for pid in faltantes(respuestas)}
    errores |= validar(respuestas)
    if errores:
        raise ErrorValidacion(errores)


def indice_100(indice_global: float) -> int:
    """Índice 1–5 de ALIX → 0–100 (spec 001, C2)."""
    return round((indice_global - 1) / 4 * 100)


def _nivel(indice_global: float, rubrica: dict) -> dict:
    nivel = int(indice_global)
    nombre, _, descripcion = rubrica["niveles"][nivel].partition(" — ")
    return {"nivel": nivel, "nombre_nivel": nombre.strip(), "descripcion_nivel": descripcion.strip()}


def _dimensiones(puntuacion: dict, rubrica: dict) -> list[dict]:
    """Radar en el orden de la rúbrica."""
    por_dim = {d["dimension"]: d for d in puntuacion["dimensiones"]}
    return [{"dimension": clave, "nombre": por_dim[clave]["nombre"],
             "puntaje": por_dim[clave]["puntaje"], "nivel": por_dim[clave]["nivel"]}
            for clave in rubrica["dimensiones"] if clave in por_dim]


def _bloqueantes(rutas: list[dict], informe: dict) -> list[dict]:
    return [{"ruta": r["ruta"], "nombre": r["nombre"], "nivel": r["nivel"],
             "criticidad": r["criticidad"], "explicacion": informe["bloqueantes"][r["ruta"]]}
            for r in rutas[:N_BLOQUEANTES]]


def diagnosticar(respuestas: dict) -> dict:
    """Diagnóstico serializable a JSON. Mismas respuestas + misma versión ⇒ mismo resultado."""
    _validar(respuestas)
    rubrica = metodologia.rubrica_madurez()
    base = desde_respuestas(respuestas)
    indice_global = base["puntuacion"]["indice_global"]

    dimensiones = _dimensiones(base["puntuacion"], rubrica)
    orden = {clave: i for i, clave in enumerate(rubrica["dimensiones"])}
    # Desempate por el orden de la rúbrica (sorted es estable y dimensiones ya viene en ese orden)
    fortalezas = sorted(dimensiones, key=lambda d: (-d["puntaje"], orden[d["dimension"]]))[:N_FORTALEZAS]
    brechas = sorted(dimensiones, key=lambda d: (d["puntaje"], orden[d["dimension"]]))

    return {
        "indice_global": indice_global,
        "indice": indice_100(indice_global),
        **_nivel(indice_global, rubrica),
        "dimensiones": dimensiones,
        "fortalezas": fortalezas,
        "brechas": brechas,
        "bloqueantes": _bloqueantes(base["rutas"], metodologia.informe()),
        "versiones": versiones.actuales(),
    }
