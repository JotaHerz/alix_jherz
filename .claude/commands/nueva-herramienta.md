Agrega a ALIX una nueva herramienta llamada: $ARGUMENTS

1. Define su esquema en `backend/app/agente/herramientas.py` (nombre, descripción clara en español, `input_schema`).
2. Implementa su función; toda consulta debe filtrar por `organizacion_id`.
3. Si escribe datos, guarda la fuente (`fuente`) para mantener la trazabilidad.
4. Agrega una prueba en `backend/tests/`.
5. Si la herramienta cambia lo que se espera en alguna fase, actualiza `metodologia/fases/`.
