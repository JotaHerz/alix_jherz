-- Diagnóstico público de la landing (spec 001, plan §7). No crea organizaciones: vive en tablas propias (ADR-003).

CREATE TABLE prospectos (                   -- se inserta si no existe; nunca se sobrescribe (REQ-3.9). La supresión borra la fila.
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  correo                citext NOT NULL UNIQUE,
  correo_verificado     timestamptz,
  contenido_confirmado  timestamptz,
  envios_detenidos      timestamptz,
  creado                timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE autorizaciones (               -- evidencia de REQ-3.4: una fila por finalidad
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  prospecto_id          uuid NOT NULL REFERENCES prospectos(id) ON DELETE CASCADE,
  finalidad             text NOT NULL,
  version_autorizacion  text NOT NULL,
  texto_mostrado        text NOT NULL,
  aceptada              boolean NOT NULL,
  fecha                 timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON autorizaciones (prospecto_id);

CREATE TABLE diagnosticos (
  id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  prospecto_id            uuid REFERENCES prospectos(id) ON DELETE SET NULL,
  clave_idempotencia      uuid NOT NULL UNIQUE,
  hash_cuerpo             text,               -- NULL tras una supresión
  respuestas              jsonb NOT NULL,
  resultado               jsonb NOT NULL,     -- sin lead score: se reenvía al prospecto en un reintento
  indice                  int  NOT NULL CHECK (indice BETWEEN 0 AND 100),
  nivel                   int  NOT NULL CHECK (nivel BETWEEN 1 AND 5),
  sector                  text NOT NULL,
  lead_score_inicial      int  NOT NULL CHECK (lead_score_inicial BETWEEN 0 AND 100),
  lead_score              int  NOT NULL CHECK (lead_score BETWEEN 0 AND 100),
  peso_correo_verificado  int  NOT NULL CHECK (peso_correo_verificado >= 0),
  versiones               jsonb NOT NULL,     -- REQ-5.6
  estado_informe          text NOT NULL DEFAULT 'pendiente',
  estado_agenda           text NOT NULL DEFAULT 'sin_agendar',
  organizacion_id         uuid REFERENCES organizaciones(id) ON DELETE SET NULL,
  convertido_por          text,
  creado                  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON diagnosticos (prospecto_id, creado);     -- límite por correo (REQ-3.10)
CREATE INDEX ON diagnosticos (creado);

CREATE TABLE registros_diagnostico (        -- snapshot por diagnóstico (REQ-3.9)
  diagnostico_id  uuid PRIMARY KEY REFERENCES diagnosticos(id) ON DELETE CASCADE,
  nombre          text NOT NULL,
  organizacion    text NOT NULL,
  cargo           text NOT NULL,
  ciudad          text NOT NULL,
  telefono        text,
  creado          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE trabajos (                     -- outbox: enviar_informe, notificar_admin, recordatorio
  id               bigserial PRIMARY KEY,
  tipo             text NOT NULL,
  payload          jsonb NOT NULL,          -- solo ids, sin datos personales
  estado           text NOT NULL DEFAULT 'pendiente',
  intentos         int  NOT NULL DEFAULT 0,
  proximo_intento  timestamptz NOT NULL DEFAULT now(),
  reservado_hasta  timestamptz,
  enviado          timestamptz,             -- p95 del informe: enviado − creado
  proveedor_ref    text,
  ultimo_error     text,
  creado           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON trabajos (proximo_intento) WHERE estado = 'pendiente';

CREATE TABLE citas (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  diagnostico_id  uuid NOT NULL REFERENCES diagnosticos(id),
  proveedor_ref   text UNIQUE,
  inicio          timestamptz,
  estado          text NOT NULL
);
CREATE INDEX ON citas (diagnostico_id);

CREATE TABLE eventos_embudo (               -- sin datos personales ni IP (REQ-9.2)
  id      bigserial PRIMARY KEY,
  tipo    text NOT NULL,
  sesion  uuid,
  seccion text,
  creado  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON eventos_embudo (tipo, creado);

CREATE TABLE solicitudes_titular (          -- al atender una supresión: correo y detalle = NULL
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  correo       citext,
  correo_hash  text,
  tipo         text NOT NULL,
  detalle      text,
  estado       text NOT NULL DEFAULT 'pendiente',
  confirmada   timestamptz,
  creado       timestamptz NOT NULL DEFAULT now(),
  resuelto     timestamptz,
  resuelto_por text
);
