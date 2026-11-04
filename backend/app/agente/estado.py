"""Máquina de estados de las fases de la metodología JHERZ."""
from dataclasses import dataclass

from app import metodologia


@dataclass
class EstadoFase:
    fase_id: int
    nombre: str
    conteos: dict[str, int]
    faltantes: dict[str, int]          # tipo -> cuántos faltan
    aprobada: bool

    @property
    def lista_para_cierre(self) -> bool:
        return not self.faltantes

    def resumen(self) -> str:
        if self.aprobada:
            return f"Fase {self.fase_id} ({self.nombre}) aprobada."
        if self.lista_para_cierre:
            return (f"Fase {self.fase_id} ({self.nombre}): entregables mínimos completos. "
                    "Puedes solicitar el cierre al consultor.")
        pend = ", ".join(f"{n} {t}" for t, n in self.faltantes.items())
        return f"Fase {self.fase_id} ({self.nombre}) en curso. Faltan: {pend}."


def evaluar(fase_id: int, conteos: dict[str, int], aprobada: bool = False) -> EstadoFase:
    f = metodologia.fase(fase_id)
    faltantes = {}
    for tipo, minimo in f["entregables_minimos"].items():
        tiene = conteos.get(tipo, 0)
        if tiene < minimo:
            faltantes[tipo] = minimo - tiene
    return EstadoFase(fase_id, f["nombre"], conteos, faltantes, aprobada)


def siguiente_fase(fase_id: int) -> int | None:
    ids = [f["id"] for f in metodologia.fases()]
    i = ids.index(fase_id)
    return ids[i + 1] if i + 1 < len(ids) else None


def puede_avanzar(estado: EstadoFase) -> tuple[bool, str]:
    if not estado.lista_para_cierre:
        return False, estado.resumen()
    f = metodologia.fase(estado.fase_id)
    if f.get("requiere_aprobacion", True) and not estado.aprobada:
        return False, "La fase cumple los entregables pero falta la aprobación del consultor."
    return True, "OK"
