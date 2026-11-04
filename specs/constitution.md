# Constitución de ALIX · JHERZ.TECH

Principios que ninguna spec, plan o tarea puede contradecir. Si una necesidad choca con
uno, se discute y se cambia aquí primero (con fecha y motivo).

1. **El método es dato.** Preguntas, pesos, umbrales, catálogos, planes, lead score y textos de autorización viven
   en YAML versionado (`metodologia/`, `encuesta/`, `politicas/`). El código los lee.
2. **Determinismo donde se decide.** Puntajes, rutas, recomendaciones y casos de uso se
   calculan con reglas; mismas entradas + misma versión ⇒ mismo resultado. El LLM explica
   y acompaña; no decide números.
3. **Humano en el ciclo.** ALIX propone; un consultor JHERZ aprueba fases, priorización,
   planes y conversiones de leads.
4. **Aislamiento y mínimo dato.** Toda consulta de cliente filtra por `organizacion_id`.
   En lo público se recoge solo lo necesario y con autorización expresa (Ley 1581 de 2012).
5. **Trazabilidad.** Cada hallazgo cita su fuente; cada diagnóstico guarda la versión del motor;
   cada requisito tiene ID y prueba.
6. **Nada expuesto de más.** En producción solo responden `/publico/*` (sin autenticación, con
   límites y anti-bot; incluye `/publico/salud`) y `/admin/*` (con sesión, salvo el inicio de sesión).
   `/docs`, `/openapi.json`, `/salud`, `/planes`, `/encuesta` y la consola quedan apagados.
7. **Secretos fuera del repositorio** y fuera de prompts y logs.
8. **Tecnología aburrida y proporcional.** Monolito modular, Postgres, servicios gestionados
   para lo genérico (correo, agenda, anti-bot). Una dependencia nueva necesita un atributo de
   calidad que la justifique, escrito en un ADR.
9. **Evidencia antes de "listo".** Una tarea se cierra con pruebas ejecutadas y su salida;
   producción requiere aprobación explícita de Jacob.

Spec-Driven Development: Specify → Clarify → Plan → Implement → Verify → Review → Update.
Specs en `specs/NNN-nombre/` con `spec.md`, `plan.md` y `tasks.md`.

## Cambios a esta constitución

- **2026-11-03 · Principios 1 y 6.** El 1 agrega los textos de autorización. El 6 lista lo único
  expuesto en producción. Motivo: la revisión de la spec 001 halló rutas y documentación de la API
  públicas fuera de `/publico`, y textos de autorización sin fuente versionada.
