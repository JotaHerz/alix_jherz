---
name: specify
description: Crea o actualiza una spec SDD (specs/NNN-nombre/spec.md) con REQ en EARS, casos límite y dudas. Úsala cuando Jacob pida una funcionalidad nueva o un cambio de alcance.
disable-model-invocation: true
---
Especifica: $ARGUMENTS

1. Lee `specs/constitution.md`, `CLAUDE.md` y las specs existentes en `specs/`. Si la petición
   cambia una spec existente, edita esa spec; no crees otra.
2. Si una ambigüedad cambia alcance, datos personales, seguridad o arquitectura, **detente**
   y devuelve solo una lista numerada de máximo 3 preguntas.
3. Escribe o actualiza `specs/NNN-nombre/spec.md` (NNN = siguiente número libre) con:
   contexto y objetivo · actores · definiciones · historias HU-n con prioridad ·
   requisitos `REQ-n.m` en EARS (CUANDO / SI…ENTONCES / MIENTRAS / DONDE) ·
   no funcionales medibles con su forma de verificación · casos límite · fuera de alcance ·
   criterios de finalización · decisiones abiertas `D#` con valor por defecto.
4. Solo el QUÉ y el POR QUÉ: sin archivos ni librerías. Marca `[SUPUESTO]` y `[NECESITA ACLARACIÓN]`.
5. Si modificas una spec aprobada, agrega una fila en "Cambios" con el motivo. Nunca cambies
   un REQ en silencio para justificar código.
6. Responde con la ruta del archivo y un resumen de 5 líneas máximo.
