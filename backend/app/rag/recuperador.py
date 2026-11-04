"""Búsqueda semántica en los documentos de UNA organización."""
import numpy as np

from app.db.repositorio import conexion
from app.ingesta.embeddings import embeber_consulta


def buscar(organizacion_id: str, consulta: str, k: int = 6) -> list[dict]:
    vec = np.array(embeber_consulta(consulta))
    with conexion() as c:
        filas = c.execute(
            "SELECT d.nombre AS documento, f.ubicacion, f.texto, "
            "1 - (f.embedding <=> %s) AS similitud "
            "FROM fragmentos f JOIN documentos d ON d.id = f.documento_id "
            "WHERE f.organizacion_id = %s "
            "ORDER BY f.embedding <=> %s LIMIT %s",
            (vec, organizacion_id, vec, k)).fetchall()
    return [{**f, "fuente": f"{f['documento']} · {f['ubicacion']}",
             "similitud": round(float(f["similitud"]), 3)} for f in filas]


def documentos(organizacion_id: str) -> list[dict]:
    with conexion() as c:
        return c.execute("SELECT nombre, tipo, creado::date::text AS fecha FROM documentos "
                         "WHERE organizacion_id = %s ORDER BY creado", (organizacion_id,)).fetchall()
