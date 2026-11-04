---
name: plan
description: Genera plan.md y tasks.md de una spec aprobada, con decisiones en ADR y tareas enlazadas a REQ. Úsala después de /specify.
disable-model-invocation: true
---
Planifica la spec: $ARGUMENTS

1. Lee la spec, `specs/constitution.md`, `docs/arquitectura.md`, los ADR en `docs/decisiones/`
   y el código que toca. No edites código.
2. `plan.md`: hechos verificados (con el comando que lo verificó) · arquitectura y módulos ·
   contrato de API · modelo de datos · flujos críticos · estrategia de pruebas por nivel ·
   seguridad y datos personales · riesgos · hallazgos del código existente.
3. Cada decisión con alternativa real va a un ADR nuevo (`ADR-NNN-titulo.md`, formato del
   repositorio: contexto, decisión, alternativas, consecuencias). Una dependencia nueva solo con
   un atributo de calidad que la justifique.
4. `tasks.md`: tareas pequeñas y ordenadas (una sesión cada una), cada una con REQ, archivos,
   **Hecho cuando** verificable y ⛔ si depende de una decisión abierta. Termina con la tabla
   de trazabilidad REQ → tareas; no afirmes cobertura que no exista.
5. Responde con las rutas creadas, las decisiones que necesita Jacob y el orden recomendado.
