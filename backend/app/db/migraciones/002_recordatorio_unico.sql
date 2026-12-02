-- REQ-6.3: un único recordatorio por diagnóstico, garantizado por la base (también con dos workers).
CREATE UNIQUE INDEX trabajos_recordatorio_unico ON trabajos ((payload->>'diagnostico_id'))
  WHERE tipo = 'recordatorio';
CREATE INDEX diagnosticos_sin_agendar ON diagnosticos (creado) WHERE estado_agenda = 'sin_agendar';
