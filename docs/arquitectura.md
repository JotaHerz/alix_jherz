# Arquitectura de ALIX

```
                ┌──────────────────────────── Consola ALIX (frontend) ───────────────────────────┐
                │  Encuesta · Carga de documentos · Chat con ALIX · Fases · Matriz · Tablero valor │
                └───────────────────────────────────────┬──────────────────────────────────────────┘
                                                        │ HTTP
┌───────────────────────────────────────────────────────▼──────────────────────────────────────────┐
│ API FastAPI (backend/app/main.py)                                                               │
│                                                                                                  │
│  ingesta/  ──► extrae PDF/Excel ─► fragmenta ─► embeddings ─► pgvector (por organización)       │
│  encuesta/ ──► respuestas ─► puntuación por dimensión ─► nivel de madurez                       │
│                                                                                                  │
│  agente/  ALIX = Claude + prompt de sistema + metodología + herramientas                         │
│     herramientas: buscar_documentos · ver_madurez · ver_estado_fase · registrar_hallazgo         │
│                   pedir_requerimiento · proponer_iniciativa · priorizar_portafolio               │
│                   crear_plan_trabajo · registrar_kpi · solicitar_cierre_fase                     │
│     estado.py: máquina de estados de las 5 fases y sus entregables mínimos                       │
│                                                                                                  │
│  medicion/ ──► línea base, KPIs por iniciativa, valor esperado vs. real                          │
└───────────────────────────────────────────────────────┬──────────────────────────────────────────┘
                                                        │
                                   Postgres 16 + pgvector (db/migraciones/)
```

## Flujo de una organización

1. El consultor crea la **organización** y carga documentos (`POST /organizaciones/{id}/documentos`).
2. La organización responde la **encuesta** (`POST /organizaciones/{id}/encuesta`); se calcula su madurez.
3. El consultor conversa con ALIX (`POST /organizaciones/{id}/conversar`). ALIX:
   - lee la fase actual y sus entregables pendientes,
   - consulta documentos y madurez con sus herramientas,
   - pide lo que falta (requerimientos abiertos),
   - registra hallazgos, iniciativas, planes y KPIs **citando la fuente**.
4. Cuando una fase cumple sus entregables mínimos, ALIX solicita el cierre; el
   consultor lo **aprueba** (`POST /organizaciones/{id}/fases/{fase}/aprobar`).
5. En la fase 5 ALIX compara línea base contra valores medidos y reporta valor entregado.

## Decisiones clave

- **Metodología como archivos** (`metodologia/`): se versiona aparte del código y
  se inyecta en el prompt del sistema; se cachea porque no cambia entre turnos.
- **RAG para texto, SQL para números.** Los Excel se guardan además como tablas
  (`datos_tabulares`) para que los cálculos no dependan de embeddings.
- **Multiempresa por `organizacion_id`** en todas las tablas, incluido el índice vectorial.
- **Persistencia del razonamiento útil:** lo que ALIX concluye queda en tablas
  (hallazgos, requerimientos, iniciativas, planes, KPIs), no solo en el chat.

## Seguridad y datos

- Documentos de clientes en almacenamiento privado; nunca en el repositorio.
- Registrar qué usuario cargó cada documento y quién aprobó cada fase.
- Antes de producción: autenticación, roles (consultor / cliente), cifrado en
  reposo y política de retención acordada con cada organización (Ley 1581 de 2012
  de protección de datos en Colombia).
