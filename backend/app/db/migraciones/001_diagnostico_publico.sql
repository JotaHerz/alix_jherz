-- Diagnóstico público de la landing (spec 001, plan §7). Aplicar con: python -m app.db.migrar
-- Datos personales SOLO en `prospectos` y `solicitudes_titular` (Ley 1581). `trabajos.payload`
-- y `eventos_embudo` llevan ids, nunca correo, nombre ni teléfono.
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE prospectos (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  correo        citext UNIQUE NOT NULL,
  nombre        text NOT NULL,
  organizacion  text NOT NULL,
  cargo         text NOT NULL,
  ciudad        text NOT NULL,
  telefono      text,                                  -- opcional (REQ-3.1)
  creado        timestamptz NOT NULL DEFAULT now(),
  actualizado   timestamptz NOT NULL DEFAULT now(),
  suprimido     timestamptz                            -- REQ-8.2: datos borrados, fila anonimizada
);

-- Evidencia de autorización (REQ-3.4): una fila por finalidad y por registro.
CREATE TABLE autorizaciones (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  prospecto_id      uuid NOT NULL REFERENCES prospectos(id),
  finalidad         text NOT NULL,                     -- informe_y_contacto | contenido_futuro
  version_politica  text NOT NULL,
  texto_mostrado    text NOT NULL,                     -- texto exacto que vio el titular
  aceptada          boolean NOT NULL,
  fecha             timestamptz NOT NULL DEFAULT now() -- UTC
);
CREATE INDEX ON autorizaciones (prospecto_id);

CREATE TABLE diagnosticos (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  prospecto_id       uuid REFERENCES prospectos(id),
  clave_idempotencia uuid UNIQUE NOT NULL,
  respuestas         jsonb NOT NULL,
  resultado          jsonb NOT NULL,                   -- salida de diagnosticar() (sin lead score)
  indice             int  NOT NULL CHECK (indice BETWEEN 0 AND 100),
  nivel              int  NOT NULL CHECK (nivel BETWEEN 1 AND 5),
  sector             text NOT NULL,
  lead_score         int  NOT NULL CHECK (lead_score BETWEEN 0 AND 100),   -- interno
  versiones          jsonb NOT NULL,                   -- REQ-5.6
  estado_informe     text NOT NULL DEFAULT 'pendiente'
                     CHECK (estado_informe IN ('pendiente', 'entregado', 'informe_no_entregado')),
  estado_agenda      text NOT NULL DEFAULT 'sin_agendar'
                     CHECK (estado_agenda IN ('sin_agendar', 'agendada', 'cancelada', 'realizada')),
  organizacion_id    uuid REFERENCES organizaciones(id) ON DELETE SET NULL,   -- al convertir (T13)
  convertido_por     text,
  creado             timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON diagnosticos (creado DESC);
CREATE INDEX ON diagnosticos (sector, nivel);
CREATE INDEX ON diagnosticos (lead_score);
CREATE INDEX ON diagnosticos (prospecto_id);

-- Outbox: se escribe en la misma transacción que el diagnóstico (T10 los procesa).
CREATE TABLE trabajos (
  id               bigserial PRIMARY KEY,
  tipo             text NOT NULL,                      -- enviar_informe | notificar_admin | recordatorio
  payload          jsonb NOT NULL,                     -- solo ids
  estado           text NOT NULL DEFAULT 'pendiente'
                   CHECK (estado IN ('pendiente', 'en_proceso', 'hecho', 'fallido')),
  intentos         int  NOT NULL DEFAULT 0,
  proximo_intento  timestamptz NOT NULL DEFAULT now(),
  ultimo_error     text,
  creado           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON trabajos (estado, proximo_intento);

CREATE TABLE citas (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  diagnostico_id  uuid NOT NULL REFERENCES diagnosticos(id),
  proveedor_ref   text UNIQUE NOT NULL,
  inicio          timestamptz NOT NULL,
  estado          text NOT NULL,
  creado          timestamptz NOT NULL DEFAULT now()
);

-- Embudo (REQ-9.1): sin datos personales ni IP.
CREATE TABLE eventos_embudo (
  id       bigserial PRIMARY KEY,
  tipo     text NOT NULL,
  sesion   uuid NOT NULL,
  seccion  text,
  creado   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON eventos_embudo (tipo, creado);

-- Derechos del titular (REQ-8.1, 8.2)
CREATE TABLE solicitudes_titular (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  correo        citext NOT NULL,
  tipo          text NOT NULL CHECK (tipo IN ('consulta', 'actualizacion', 'supresion')),
  detalle       text,
  estado        text NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'resuelta', 'rechazada')),
  creado        timestamptz NOT NULL DEFAULT now(),
  resuelto      timestamptz,
  resuelto_por  text
);
