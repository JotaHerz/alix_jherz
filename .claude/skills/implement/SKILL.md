---
name: implement
description: Implementa UNA tarea de un tasks.md aprobado con pruebas primero (ej. /implement 001 T03).
disable-model-invocation: true
---
Implementa la tarea: $ARGUMENTS

1. Ubica la tarea en `specs/<spec>/tasks.md`. Si tiene ⛔ y la decisión no está tomada en la
   spec, detente y pregunta.
2. Lee los REQ de la tarea en `spec.md`, la sección del `plan.md` y los archivos a tocar.
   Respeta las reglas de `CLAUDE.md` (aislamiento por `organizacion_id`, método en YAML,
   topes desde el plan, sin datos personales en logs).
3. Escribe primero las pruebas que expresan el "Hecho cuando" y córrelas: deben fallar.
4. Implementa lo mínimo para que pasen. No toques archivos fuera del alcance de la tarea;
   si hace falta, dilo antes.
5. Corre `cd backend && python -m pytest -q` (y `npm test` en `frontend/landing` si aplica).
   Pega la salida real. Si algo no pudo ejecutarse, dilo como "no ejecutado" y por qué.
6. Si te desviaste del plan o de la spec, actualiza esos documentos y explícalo.
7. Marca la tarea `[x]` en `tasks.md` con la evidencia (comando y resultado) y haz commit:
   `feat(001): T0X <resumen>`.
8. Cierra con el informe: Objetivo, Resultado, Archivos, Especificación, Pruebas
   (ejecutadas/fallidas/no ejecutadas/bloqueadas), Revisión, Riesgos, Siguiente paso.
