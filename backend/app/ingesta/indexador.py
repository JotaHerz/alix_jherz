"""Carga de un documento: valida cupo → extrae → convierte a .md → fragmenta → indexa."""
import json
import shutil
from pathlib import Path

import numpy as np

from app import metodologia
from app.config import config
from app.db.repositorio import Repositorio, conexion
from app.ingesta import cuotas
from app.ingesta.embeddings import embeber_documentos
from app.ingesta.extractores import contar_paginas_pdf, extraer, filas
from app.ingesta.fragmentacion import fragmentar
from app.ingesta.markdown import a_markdown, dividir_secciones


def indexar(organizacion_id: str, origen: Path, nombre: str, cargado_por: str | None = None,
            solicitud_id: str | None = None) -> dict:
    repo = Repositorio(organizacion_id)
    politica = repo.politica()                     # topes según el plan de la organización
    if politica["plan"] == metodologia.PLAN_PENDIENTE:
        raise cuotas.CargaRechazada("Antes de cargar documentos, completa la encuesta y elige el plan. "
                                    "Los documentos que se piden dependen de ese resultado.")

    # 1. Control de carga
    solicitud = repo.solicitud(solicitud_id) if solicitud_id else None
    if solicitud_id and not solicitud:
        raise cuotas.CargaRechazada("La solicitud indicada no existe para esta organización.")
    paginas = contar_paginas_pdf(origen) if origen.suffix.lower() == ".pdf" else None
    huella = cuotas.validar(origen, repo.estado_cupo(), con_solicitud=bool(solicitud),
                            paginas=paginas, politica=politica)

    # 2. Extracción y conversión a Markdown
    ext = extraer(origen)
    if ext.vacia:
        raise cuotas.CargaRechazada("No se pudo leer texto del archivo. Si es un PDF escaneado, "
                                    "carga una versión con texto seleccionable.")
    ruta_trabajo = solicitud["ruta"] if solicitud else "general"
    doc = a_markdown(ext, nombre, {"organizacion": organizacion_id, "ruta": ruta_trabajo,
                                   "solicitud": solicitud["nombre"] if solicitud else None,
                                   "sha256": huella[:16]}, politica)
    tope = politica["markdown"]["max_tokens_documento"]
    if doc.tokens > tope:
        raise cuotas.CargaRechazada(f"El documento equivale a unos {doc.tokens:,} tokens y el máximo es {tope:,}. "
                                    "Divídelo o carga solo las secciones que responden a la solicitud.")

    # 3. Guardar original, .md y ficha
    base = config.alix_dir_datos / organizacion_id
    (base / "originales").mkdir(parents=True, exist_ok=True)
    (base / "md").mkdir(parents=True, exist_ok=True)
    original = base / "originales" / nombre
    shutil.copy(origen, original)
    md_ruta = base / "md" / f"{Path(nombre).stem}.md"
    ficha_ruta = base / "md" / f"{Path(nombre).stem}.ficha.md"
    md_ruta.write_text(doc.markdown, encoding="utf-8")
    ficha_ruta.write_text(doc.ficha, encoding="utf-8")

    # 4. Fragmentos por sección del .md + embeddings
    piezas = [(titulo, f) for titulo, texto in dividir_secciones(doc.markdown) for f in fragmentar(texto)]
    vectores = embeber_documentos([p[1] for p in piezas]) if piezas else []

    with conexion() as c:
        doc_id = c.execute(
            "INSERT INTO documentos (organizacion_id, nombre, tipo, ruta, ruta_trabajo, solicitud_id, md_ruta, "
            "ficha_ruta, tokens, tokens_ficha, sha256, cargado_por) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            (organizacion_id, nombre, ext.tipo, str(original), ruta_trabajo, solicitud_id, str(md_ruta),
             str(ficha_ruta), doc.tokens, doc.tokens_ficha, huella, cargado_por)).fetchone()["id"]
        for orden, ((ubic, texto), vec) in enumerate(zip(piezas, vectores)):
            c.execute("INSERT INTO fragmentos (organizacion_id, documento_id, orden, ubicacion, texto, embedding) "
                      "VALUES (%s, %s, %s, %s, %s, %s)",
                      (organizacion_id, doc_id, orden, ubic, texto, np.array(vec)))
        for hoja, df in ext.hojas.items():
            for fila in filas(df):
                c.execute("INSERT INTO datos_tabulares (organizacion_id, documento_id, hoja, fila) "
                          "VALUES (%s, %s, %s, %s)",
                          (organizacion_id, doc_id, hoja, json.dumps(fila, ensure_ascii=False, default=str)))
        if solicitud_id:
            c.execute("UPDATE solicitudes_documento SET estado = 'recibido', documento_id = %s "
                      "WHERE id = %s AND organizacion_id = %s", (doc_id, solicitud_id, organizacion_id))

    cupo = repo.estado_cupo()
    return {"documento_id": str(doc_id), "ruta": ruta_trabajo, "tokens": doc.tokens,
            "tokens_ficha": doc.tokens_ficha, "secciones": len(doc.secciones), "fragmentos": len(piezas),
            "hojas": list(ext.hojas),
            "cupo_restante": politica["carga"]["max_archivos_total"] - cupo.total_cargados}
