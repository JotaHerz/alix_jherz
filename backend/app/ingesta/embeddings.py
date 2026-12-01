"""Embeddings configurables. Por defecto, modelo multilingüe local (sentence-transformers).

Para cambiar de proveedor (por ejemplo Voyage AI u OpenAI), reemplaza estas dos
funciones y ajusta ALIX_EMBEDDINGS_DIM y la columna vector() del esquema.
"""
from functools import lru_cache

from app.config import config


@lru_cache
def _modelo():
    from sentence_transformers import SentenceTransformer   # extra opcional: pip install -e ".[embeddings]"
    return SentenceTransformer(config.alix_embeddings_modelo)


def embeber_documentos(textos: list[str]) -> list[list[float]]:
    # Los modelos e5 esperan el prefijo "passage: " / "query: "
    return _modelo().encode([f"passage: {t}" for t in textos], normalize_embeddings=True).tolist()


def embeber_consulta(texto: str) -> list[float]:
    return _modelo().encode(f"query: {texto}", normalize_embeddings=True).tolist()
