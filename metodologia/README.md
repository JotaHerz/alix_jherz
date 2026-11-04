# Metodología JHERZ · "Del diagnóstico al valor"

> Propuesta metodológica propia de JHERZ.TECH, en proceso de formalización y validación.
> Este directorio es la **fuente de verdad** que ALIX usa para trabajar.

## Las cinco fases

| # | Fase | Pregunta que responde | Entregable principal |
|---|---|---|---|
| 1 | Análisis del negocio | ¿Cómo funciona la organización y qué quiere lograr? | Mapa del negocio y objetivos |
| 2 | Diagnóstico de madurez y habilidades | ¿Dónde está hoy y qué le falta? | Diagnóstico de madurez con brechas |
| 3 | Portafolio de automatizaciones y herramientas | ¿Qué conviene hacer y en qué orden? | Portafolio priorizado |
| 4 | Implementación por generación de valor | ¿Cómo lo ejecutamos? | Plan de trabajo por olas |
| 5 | Medición del valor | ¿Qué valor real se entregó? | Informe de valor entregado |

## Arranque: la encuesta define la ruta

Antes de la fase 1, la encuesta de madurez calcula la **criticidad de cada ruta**
(una por dimensión) y con ella se **recomienda un plan**. La organización elige su
plan después de la encuesta; las rutas críticas marcan el orden de trabajo y, con
los cupos del plan elegido, determinan qué documentos de contexto se piden.
Cada documento se convierte a Markdown y se analiza con presupuesto de tokens.
Detalle: `docs/proceso-carga-y-rutas.md`.

## Archivos

- `fases.yaml` — definición estructurada que lee el código (entregables mínimos y criterios de cierre).
- `fases/0X-*.md` — guía detallada de cada fase que ALIX recibe como contexto.
- `rubricas/madurez.yaml` — dimensiones y niveles de madurez digital.
- `rubricas/priorizacion.yaml` — criterios y pesos para priorizar iniciativas.
- `rutas.yaml` — rutas de criticidad, palabras clave y catálogo de documentos por ruta.
- `../politicas/carga.yaml` — topes de archivos, tokens y cupos por nivel de criticidad.

## Cómo editarla

1. Cambia primero el `.md` de la fase (el razonamiento).
2. Refleja el cambio en `fases.yaml` si cambian entregables o criterios.
3. Corre `pytest` para verificar que el código sigue alineado.

Las secciones marcadas **[JHERZ: completar]** esperan el criterio propio de Jacob.
