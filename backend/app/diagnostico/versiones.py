"""Versión del motor: `version` + sha256[:12] de cada archivo del método (spec REQ-5.6)."""
import hashlib
from functools import lru_cache
from pathlib import Path

import yaml

from app.config import DIR_ENCUESTA, DIR_METODOLOGIA, DIR_POLITICAS

VERSION_MOTOR = "1.0.0"

ARCHIVOS: dict[str, Path] = {
    "encuesta": DIR_ENCUESTA / "madurez_digital.yaml",
    "madurez": DIR_METODOLOGIA / "rubricas" / "madurez.yaml",
    "priorizacion": DIR_METODOLOGIA / "rubricas" / "priorizacion.yaml",
    "rutas": DIR_METODOLOGIA / "rutas.yaml",
    "carga": DIR_POLITICAS / "carga.yaml",
    "casos_uso": DIR_METODOLOGIA / "catalogo" / "casos_uso.yaml",
    "informe": DIR_METODOLOGIA / "catalogo" / "informe.yaml",
    "lead_score": DIR_POLITICAS / "lead_score.yaml",      # se crea en T05
}


def version_archivo(ruta: Path) -> dict:
    """El hash ignora el fin de línea: git con autocrlf da CRLF en Windows y LF en Docker."""
    contenido = ruta.read_bytes().replace(b"\r\n", b"\n")
    datos = yaml.safe_load(contenido)
    if not isinstance(datos, dict) or "version" not in datos:
        raise ValueError(f"{ruta.name} no declara `version`")
    return {"version": datos["version"], "sha256": hashlib.sha256(contenido).hexdigest()[:12]}


@lru_cache
def _por_archivo() -> dict[str, dict]:
    """Una vez por proceso, igual que los YAML que carga `metodologia`."""
    return {clave: version_archivo(ruta) for clave, ruta in ARCHIVOS.items() if ruta.exists()}


def versiones() -> dict:
    return {**{clave: dict(entrada) for clave, entrada in _por_archivo().items()}, "motor": VERSION_MOTOR}
