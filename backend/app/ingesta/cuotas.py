"""Validación de carga: formato, tamaño, páginas, cupos y duplicados."""
import hashlib
from dataclasses import dataclass
from pathlib import Path

from app import metodologia


class CargaRechazada(ValueError):
    """Mensaje pensado para mostrarse al cliente tal cual."""


@dataclass
class EstadoCupo:
    total_cargados: int          # documentos ya cargados por la organización
    libres_cargados: int         # documentos sin solicitud asociada
    hashes: set[str]             # sha256 de los ya cargados


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def validar(ruta: Path, estado: EstadoCupo, con_solicitud: bool,
            paginas: int | None = None, politica: dict | None = None) -> str:
    """Lanza CargaRechazada si no cumple; si cumple devuelve el hash del archivo."""
    c = (politica or metodologia.politica_carga())["carga"]

    ext = ruta.suffix.lower()
    if ext not in c["formatos_permitidos"]:
        raise CargaRechazada(f"El formato {ext or '(sin extensión)'} no está permitido. "
                             f"Formatos aceptados: {', '.join(c['formatos_permitidos'])}.")

    mb = ruta.stat().st_size / (1024 * 1024)
    if mb > c["max_mb_por_archivo"]:
        raise CargaRechazada(f"El archivo pesa {mb:.1f} MB y el máximo es {c['max_mb_por_archivo']} MB. "
                             "Comprímelo o carga solo la parte relevante.")

    if paginas is not None and paginas > c["max_paginas_pdf"]:
        raise CargaRechazada(f"El PDF tiene {paginas} páginas y el máximo es {c['max_paginas_pdf']}. "
                             "Divídelo o carga solo las páginas que responden a la solicitud.")

    if estado.total_cargados >= c["max_archivos_total"]:
        raise CargaRechazada(f"Se alcanzó el tope de {c['max_archivos_total']} documentos para esta organización. "
                             "Reemplaza un documento existente o pide ampliar el cupo al consultor.")

    if not con_solicitud and estado.libres_cargados >= c["max_archivos_libres"]:
        raise CargaRechazada(f"Ya hay {c['max_archivos_libres']} documentos cargados sin solicitud. "
                             "Asocia este archivo a una de las solicitudes pendientes.")

    huella = sha256(ruta)
    if c.get("rechazar_duplicados", True) and huella in estado.hashes:
        raise CargaRechazada("Este documento ya fue cargado antes (mismo contenido).")
    return huella
