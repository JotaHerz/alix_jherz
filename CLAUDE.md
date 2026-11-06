# ALIX — Contexto para Claude Code

ALIX es el agente de transformación digital y producto insignia de **JHERZ.TECH**
(Jacob Henríquez Ruiz). Lema: *"La inteligencia que impulsa tu transformación.
Conoce tu organización. Comprende tus objetivos. Convierte las ideas en resultados."*

ALIX acompaña a una organización a lo largo de la metodología JHERZ
**"Del diagnóstico al valor"**: pide requerimientos, construye planes de trabajo,
evalúa avances y ayuda en la implementación.

## Cómo está organizado el repositorio

| Carpeta | Qué contiene |
|---|---|
| `metodologia/` | La metodología JHERZ: fases, rúbricas y plantillas. **Es la fuente de verdad del método.** ALIX la carga como contexto fijo. |
| `encuesta/` | Encuesta de madurez digital (YAML) y su esquema de puntuación. |
| `backend/app/agente/` | Bucle del agente, prompt del sistema, herramientas y máquina de estados de fases. |
| `politicas/carga.yaml` | **Planes comerciales** (Esencial, Profesional, Empresarial): topes de archivos, formatos, tamaño, tokens por documento/búsqueda/mes y cupos por nivel de criticidad. |
| `backend/app/ingesta/` | Control de cupos, extracción, **conversión híbrida a .md** (MarkItDown para Word/PowerPoint/HTML; conversor propio para PDF y Excel) + ficha, fragmentación por sección e indexación. |
| `backend/app/rutas/` | Rutas de criticidad desde la encuesta y plan documental con tope. |
| `backend/app/rag/` | Recuperación semántica filtrada por organización. |
| `backend/app/medicion/` | Línea base, KPIs y valor entregado. |
| `backend/app/db/` | Esquema Postgres + pgvector (multiempresa): `migraciones/*.sql` + `migrar.py`; `repositorio.py` (consola), `repositorio_publico.py` (landing) y `repositorio_admin.py` (`/admin`). |
| `evals/` | Casos de prueba con empresas ficticias para medir la calidad de ALIX. |
| `docs/` | Arquitectura, hoja de ruta y decisiones (ADR). |
| `frontend/landing/` | Landing de JHERZ.TECH con el **diagnóstico gratuito** (Astro + isla React). Spec 001. |
| `frontend/` (resto) | Consola de ALIX (feature 002, pendiente). |
| `specs/` | SDD: `constitution.md` y una carpeta por feature con `spec.md`, `plan.md`, `tasks.md`. |
| `metodologia/catalogo/` | Casos de uso y textos del informe del diagnóstico público (borrador, lo valida JHERZ). |
| `politicas/lead_score.yaml` | Pesos del lead score (interno, nunca se muestra al prospecto). Se crea en T05. |
| `politicas/autorizacion.yaml` | Textos de autorización por versión; el servidor los resuelve, nunca el cliente. Se crea en T08. |
| `backend/app/api/` | Routers: `publico` (landing), `admin` (Jacob), `consola` (ALIX por organización). |
| `backend/app/diagnostico/` | Motor puro del diagnóstico público: índice 0–100, casos de uso, valor, lead score. |

## Reglas que no se rompen

1. **Aislamiento por organización.** Toda consulta a la base de datos y al índice
   vectorial filtra por `organizacion_id`. Nunca mezclar datos entre clientes.
2. **La metodología vive en `metodologia/`, no en el código.** Si cambia el método,
   se editan esos archivos; el código solo los lee.
3. **Humano en el ciclo.** ALIX propone; un consultor JHERZ aprueba el cierre de
   cada fase, la priorización y el plan final (`aprobado_por` en la base de datos).
4. **Trazabilidad.** Cada hallazgo o recomendación de ALIX cita su fuente
   (documento y fragmento, respuesta de encuesta o dato del consultor).
5. **Datos de clientes fuera del repositorio.** `datos/` está en `.gitignore`.
   Nunca commitear archivos de clientes ni `.env`.
6. **Todo documento pasa a Markdown antes del análisis** y respeta los topes de
   `politicas/carga.yaml`. ALIX lee ficha → fragmentos/secciones, nunca el archivo
   completo. Las filas de Excel se consultan en `datos_tabulares`, no en el prompt.
   Flujo completo: `docs/proceso-carga-y-rutas.md`.
7. **El plan se elige después de la encuesta.** La organización se crea sin plan
   (`previo_al_plan`: no se cargan documentos). `PUT /organizaciones/{id}/plan` exige
   la encuesta completa y genera el plan documental.
8. **Los topes vienen del plan de la organización**, nunca de constantes en el código:
   usa `repo.politica()` o `metodologia.politica_carga(plan)`. Excel y PDF no pasan
   por MarkItDown (ver `docs/decisiones/ADR-002-markitdown.md`).
9. **En producción solo responden `/publico/*` (sin autenticación, incluye `/publico/salud`) y
   `/admin/*` (con sesión, salvo el inicio de sesión).** `/docs`, `/openapi.json`, `/salud`, `/planes`,
   `/encuesta` y la consola (`/organizaciones/...`) no se montan
   en producción (`ALIX_HABILITAR_CONSOLA=false`) hasta la feature 002. Ver ADR-003.
10. **El flujo público no llama a Claude** y no guarda datos personales antes del registro
    con autorización (Ley 1581). Ningún correo, nombre o teléfono en logs ni eventos.
    `ctx_dolor` no es pública. El registro es un snapshot por diagnóstico: `prospectos` no se sobrescribe.

## Stack

- Python 3.11+, FastAPI, SDK `anthropic` (API de Mensajes con uso de herramientas).
- Postgres 16 + pgvector (`docker compose up -d db`).
- Embeddings configurables (por defecto un modelo multilingüe local, ver `config.py`).
- Modelo de Claude configurable con `ALIX_MODELO` en `.env`.

## Comandos

```bash
docker compose up -d db                 # base de datos; el esquema lo crea migrar. Puerto ocupado: ALIX_DB_PUERTO y DATABASE_URL en .env
cd backend && pip install -e ".[dev,conversores,embeddings]"   # dependencias
uvicorn app.main:app --reload           # API en http://localhost:8000 (consola y /docs: ALIX_HABILITAR_CONSOLA=true en .env)
pytest                                  # pruebas
python -m evals.correr                  # evaluaciones (cuando existan casos)
python -m app.db.migrar                 # migraciones SQL pendientes
pytest -m db                            # pruebas contra Postgres, en bases temporales (`pytest` solo las omite)
cd frontend/landing && npm run dev      # landing en http://localhost:4321 (desde T15)
npm test                                # Vitest · npx playwright test → E2E
npm run test:flujo                      # E2E completo contra API y Postgres reales, con correo falso (necesita Docker; DATABASE_URL con :5433 en este equipo)
```

En Windows usa `python` (no `python3`) y un entorno en `backend/.venv`. Las pruebas de PDF
(`-m pdf`) corren en Docker porque WeasyPrint necesita librerías del sistema.

## Cómo trabajamos (SDD)

- Flujo: `/specify` → `/plan` → `/implement <spec> <tarea>` → `/verify` → `/review`.
- Una tarea de `tasks.md` por sesión; `/clear` entre tareas. Explora en plan mode antes de editar.
- Feature activa: `specs/001-diagnostico-landing/` (empieza por su `tasks.md`).
- Si una tarea tiene ⛔, la decisión está en la tabla "Decisiones abiertas" de la spec: pregunta.
- Hooks: `.claude/hooks/proteger_rutas.py` bloquea `.env` y `datos/`; `verificar_al_terminar.py`
  corre las pruebas al cerrar cada turno y falla si falta pytest. Se activan al instalar `.claude/` en T00.
- Al compactar, conserva: tarea en curso, archivos modificados y último resultado de pruebas.

## Estilo

- Código, nombres de dominio y comentarios en español; identificadores sin tildes.
- Funciones pequeñas y tipadas. Pruebas en `backend/tests/` para toda lógica de
  puntuación, priorización y transición de fases.
- Textos que ve el cliente: tono profesional, cercano y claro, alineado con la
  marca JHERZ.TECH ("Datos que deciden. Tecnología que transforma").
