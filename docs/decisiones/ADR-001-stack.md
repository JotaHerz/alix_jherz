# ADR-001 · Stack base de ALIX

**Estado:** aceptada · 2026-11-03

## Contexto
ALIX necesita: conversar con herramientas, recuperar información de documentos de
cada cliente, guardar estado estructurado por fase y medir valor en el tiempo.

## Decisión
- **Claude vía API de Mensajes con uso de herramientas** para el agente. El bucle
  vive en nuestro código para controlar qué puede hacer ALIX y registrar cada acción.
- **Postgres + pgvector**: una sola base para datos estructurados y vectores,
  con filtro por organización en la misma consulta.
- **FastAPI** para la API; **Python** por el ecosistema de extracción (PDF, Excel).

## Alternativas consideradas
- Base vectorial dedicada (Pinecone, Qdrant): más piezas que operar en el MVP.
- Frameworks de agentes de terceros: menos control sobre la trazabilidad.

## Consecuencias
- Hay que gestionar migraciones de esquema (Alembic en la etapa 2).
- Si el volumen de documentos crece mucho, revisar índices HNSW y particionado.
