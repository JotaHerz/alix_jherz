"""Carga la metodología JHERZ desde metodologia/ (fuente de verdad del método)."""
from functools import lru_cache
from pathlib import Path

import yaml

from app.config import DIR_ENCUESTA, DIR_METODOLOGIA, DIR_POLITICAS


def _yaml(ruta: Path) -> dict:
    return yaml.safe_load(ruta.read_text(encoding="utf-8"))


@lru_cache
def fases() -> list[dict]:
    return _yaml(DIR_METODOLOGIA / "fases.yaml")["fases"]


def fase(fase_id: int) -> dict:
    for f in fases():
        if f["id"] == fase_id:
            return f
    raise ValueError(f"Fase {fase_id} no existe en la metodología")


@lru_cache
def rubrica_madurez() -> dict:
    return _yaml(DIR_METODOLOGIA / "rubricas" / "madurez.yaml")


@lru_cache
def rubrica_priorizacion() -> dict:
    return _yaml(DIR_METODOLOGIA / "rubricas" / "priorizacion.yaml")


@lru_cache
def encuesta() -> dict:
    return _yaml(DIR_ENCUESTA / "madurez_digital.yaml")


@lru_cache
def rutas() -> dict:
    return _yaml(DIR_METODOLOGIA / "rutas.yaml")


@lru_cache
def informe() -> dict:
    """Textos del informe del diagnóstico público (bloqueantes, 30-60-90, riesgos)."""
    return _yaml(DIR_METODOLOGIA / "catalogo" / "informe.yaml")


@lru_cache
def catalogo_casos() -> dict:
    return _yaml(DIR_METODOLOGIA / "catalogo" / "casos_uso.yaml")


@lru_cache
def lead_score() -> dict:
    """Pesos del lead score (interno, nunca se muestra al prospecto)."""
    return _yaml(DIR_POLITICAS / "lead_score.yaml")


@lru_cache
def consentimiento() -> dict:
    """Textos y versiones de la autorización de datos (Ley 1581)."""
    return _yaml(DIR_POLITICAS / "consentimiento.yaml")


def _fusionar(base: dict, encima: dict) -> dict:
    salida = dict(base)
    for k, v in encima.items():
        salida[k] = _fusionar(salida[k], v) if isinstance(v, dict) and isinstance(salida.get(k), dict) else v
    return salida


@lru_cache
def _politicas() -> dict:
    return _yaml(DIR_POLITICAS / "carga.yaml")


def planes() -> dict[str, dict]:
    return {clave: {"nombre": p["nombre"], "descripcion": p.get("descripcion", "")}
            for clave, p in _politicas()["planes"].items()}


PLAN_PENDIENTE = "pendiente"


def reglas_recomendacion() -> dict:
    return _politicas()["recomendacion"]


@lru_cache
def politica_carga(plan: str | None = None) -> dict:
    """Política efectiva: 'comun' + el plan. Sin plan (aún no elegido): 'previo_al_plan'."""
    datos = _politicas()
    if plan in (None, PLAN_PENDIENTE):
        efectiva = _fusionar(datos["comun"], datos["previo_al_plan"])
        efectiva["plan"] = PLAN_PENDIENTE
        return efectiva
    if plan not in datos["planes"]:
        raise ValueError(f"Plan desconocido: {plan}. Disponibles: {', '.join(datos['planes'])}")
    efectiva = _fusionar(datos["comun"], datos["planes"][plan])
    efectiva["plan"] = plan
    return efectiva


@lru_cache
def texto_completo() -> str:
    """Toda la metodología en texto, para el prompt de sistema de ALIX."""
    partes = [(DIR_METODOLOGIA / "README.md").read_text(encoding="utf-8")]
    for f in fases():
        partes.append((DIR_METODOLOGIA / f["guia"]).read_text(encoding="utf-8"))
    partes.append("## Rúbrica de madurez\n" + yaml.safe_dump(rubrica_madurez(), allow_unicode=True))
    partes.append("## Rúbrica de priorización\n" + yaml.safe_dump(rubrica_priorizacion(), allow_unicode=True))
    return "\n\n---\n\n".join(partes)
