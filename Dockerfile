# API de ALIX + informe PDF (ADR-004: un Render Web Service). WeasyPrint necesita Pango.
#   docker build -t alix-api .                                  # imagen de producción
#   docker build --target pruebas -t alix-pruebas .              # con pruebas
#   docker run --rm alix-pruebas python -m pytest -m pdf
# El código corre desde /srv/alix/backend: app/config.py busca encuesta/, metodologia/ y
# politicas/ al lado de backend/ (RAIZ). Sin datos de clientes ni .env (ver .dockerignore).
# Fuente: DejaVu Sans (bookworm no trae Montserrat). Para la marca, agregar los TTF (OFL) de Montserrat.

FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
      fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/alix
COPY backend/pyproject.toml backend/
COPY backend/app backend/app
RUN pip install -e "./backend[pdf]"
COPY encuesta encuesta
COPY metodologia metodologia
COPY politicas politicas
RUN useradd --system --create-home --uid 10001 alix          # home: caché de fontconfig
WORKDIR /srv/alix/backend

FROM base AS pruebas
RUN pip install -e ".[pdf,dev]"
COPY backend/tests tests
COPY evals ../evals
USER alix
CMD ["python", "-m", "pytest", "-q"]

FROM base AS produccion
USER alix
EXPOSE 8000
# Render define PORT. La consola queda apagada salvo ALIX_HABILITAR_CONSOLA=true (C8).
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
