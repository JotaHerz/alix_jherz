"""Versión del motor (REQ-5.5, 5.6): versión declarada + huella de cada fuente del método."""
import hashlib
from pathlib import Path

import yaml

from app.config import DIR_ENCUESTA, DIR_METODOLOGIA, DIR_POLITICAS

MOTOR = "1.0.0"     # súbela cuando cambie la lógica de app/diagnostico

FUENTES: dict[str, Path] = {
    "encuesta": DIR_ENCUESTA / "madurez_digital.yaml",
    "rubrica": DIR_METODOLOGIA / "rubricas" / "madurez.yaml",
    "rutas": DIR_METODOLOGIA / "rutas.yaml",
    "catalogo": DIR_METODOLOGIA / "catalogo" / "casos_uso.yaml",
    "informe": DIR_METODOLOGIA / "catalogo" / "informe.yaml",
    "lead_score": DIR_POLITICAS / "lead_score.yaml",
}


def huella(texto: str) -> str:
    """sha256[:12] del texto con fin de línea normalizado: la misma en Windows (CRLF) y Linux."""
    return hashlib.sha256(texto.replace("\r\n", "\n").encode("utf-8")).hexdigest()[:12]


def actuales() -> dict:
    salida: dict = {}
    for nombre, ruta in FUENTES.items():
        texto = ruta.read_text(encoding="utf-8")
        salida[nombre] = {"version": (yaml.safe_load(texto) or {}).get("version"), "sha256": huella(texto)}
    salida["motor"] = MOTOR
    return salida
