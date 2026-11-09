-- Spec 002 · consola del consultor (plan §4, ADR-005 y ADR-006). Todas las tablas siguen filtrando por organizacion_id.

-- Organización de prueba o de cliente (D2): lo que ya existe es de cliente, porque es lo seguro.
-- turno_desde es el candado de un turno de ALIX: NULL = libre; vence a los 10 minutos (ADR-005).
ALTER TABLE organizaciones
  ADD COLUMN tipo        text NOT NULL DEFAULT 'cliente' CHECK (tipo IN ('prueba', 'cliente')),
  ADD COLUMN turno_desde timestamptz;

-- El Markdown y la ficha pasan a la base y el original no se conserva (ADR-006).
-- md_ruta y ficha_ruta quedan sin uso desde T02; se borran en una migración posterior, cuando nada los lea.
ALTER TABLE documentos
  ADD COLUMN markdown text,
  ADD COLUMN ficha    text,
  ALTER COLUMN ruta DROP NOT NULL;

-- Búsqueda léxica en español (ADR-006). La columna embedding se conserva para el modo semántico.
ALTER TABLE fragmentos
  ADD COLUMN tsv tsvector GENERATED ALWAYS AS (to_tsvector('spanish', texto)) STORED;
CREATE INDEX fragmentos_tsv_idx ON fragmentos USING gin (tsv);

-- Fuente estructurada y verificada (REQ-6.1, 6.2). Solo lo verificado cuenta para el cierre de fase.
-- fuente_ref: {tipo: documento|encuesta|consultor|sistema, documento_id?, fragmento_id?, seccion?, pregunta_id?, cita?}
ALTER TABLE registros
  ADD COLUMN fuente_ref        jsonb,
  ADD COLUMN fuente_verificada boolean NOT NULL DEFAULT false;
UPDATE registros SET fuente_verificada = true, fuente_ref = '{"tipo": "sistema"}'
 WHERE tipo IN ('encuesta_completa', 'eleccion_plan', 'priorizacion', 'solicitud_cierre');

-- Quién resolvió un requerimiento o lo aceptó como supuesto, y cuándo (REQ-6.3). Identidad de la sesión.
ALTER TABLE requerimientos
  ADD COLUMN atendido_por text,
  ADD COLUMN atendido     timestamptz;

-- Agrupa los mensajes de un turno: el historial se corta por turnos, no por mensajes (REQ-5.4).
ALTER TABLE mensajes ADD COLUMN turno uuid;
CREATE INDEX mensajes_turno_idx ON mensajes (organizacion_id, turno);
