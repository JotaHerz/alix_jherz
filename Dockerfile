# API de ALIX con las librerías de WeasyPrint (ADR-004). Se construye desde la raíz del repositorio.
# Conserva la estructura del repositorio porque app/config.py ubica metodologia/, encuesta/ y politicas/ desde su ruta.
#   Producción: docker build -t alix .
#   Pruebas PDF: docker build --target pruebas -t alix-pruebas . && docker run --rm alix-pruebas
FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-inter fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/alix
# Primero las dependencias, con un paquete vacío: así un cambio de código no vuelve a descargarlas.
COPY backend/pyproject.toml backend/requirements.lock backend/
RUN mkdir -p backend/app && touch backend/app/__init__.py && pip install -c backend/requirements.lock -e ./backend
COPY backend/app backend/app
COPY metodologia metodologia
COPY encuesta encuesta
COPY politicas politicas
WORKDIR /srv/alix/backend

FROM base AS pruebas
RUN pip install "pytest>=8.0"
COPY backend/tests/test_informe_pdf.py tests/test_informe_pdf.py
CMD ["pytest", "-m", "pdf", "-q", "tests/test_informe_pdf.py"]

FROM base AS produccion
# Con carpeta personal: sin ella, WeasyPrint no puede guardar la caché de fuentes y la recalcula en cada PDF.
RUN useradd --system --uid 10001 --create-home alix
USER alix
# Un solo proceso: el límite por IP vive en memoria y el worker corre en este mismo contenedor (ADR-004).
# Sin registro de accesos: las rutas de los enlaces firmados llevan el token (plan §11).
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-access-log"]
