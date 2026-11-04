-- Esquema de ALIX · Postgres 16 + pgvector. Todas las tablas llevan organizacion_id.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS citext;

CREATE TABLE organizaciones (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  nombre        text NOT NULL,
  sector        text,
  plan          text,                    -- NULL hasta elegirlo DESPUÉS de la encuesta (politicas/carga.yaml)
  fase_actual   int  NOT NULL DEFAULT 1,
  creado        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE documentos (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  nombre           text NOT NULL,
  tipo             text NOT NULL,          -- pdf | excel | csv | texto
  ruta             text NOT NULL,          -- archivo original
  ruta_trabajo     text NOT NULL DEFAULT 'general',  -- ruta de criticidad (procesos, datos...)
  solicitud_id     uuid,                   -- solicitud que atiende (FK abajo)
  md_ruta          text,                   -- .md completo
  ficha_ruta       text,                   -- ficha .md (lo primero que lee ALIX)
  tokens           int,                    -- tokens estimados del .md
  tokens_ficha     int,
  sha256           text,
  cargado_por      text,
  creado           timestamptz NOT NULL DEFAULT now(),
  UNIQUE (organizacion_id, sha256)
);

-- Rutas de criticidad calculadas desde la encuesta
CREATE TABLE rutas_organizacion (
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  ruta             text NOT NULL,
  nombre           text NOT NULL,
  puntaje          numeric NOT NULL,
  criticidad       int  NOT NULL,
  nivel            text NOT NULL,          -- critica | alta | media | baja
  relevante        boolean NOT NULL,       -- el objetivo/dolor la menciona
  orden            int  NOT NULL,
  cupo_documentos  int  NOT NULL,
  calculado        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organizacion_id, ruta)
);

-- Documentos de contexto solicitados a la organización
CREATE TABLE solicitudes_documento (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  ruta             text NOT NULL,          -- 'base' o clave de ruta
  catalogo_id      text,                   -- id en metodologia/rutas.yaml (null si lo pidió ALIX)
  nombre           text NOT NULL,
  para_que         text NOT NULL,
  prioridad        int  NOT NULL,
  orden            int  NOT NULL,
  origen           text NOT NULL DEFAULT 'encuesta',  -- encuesta | alix | consultor
  estado           text NOT NULL DEFAULT 'pendiente', -- pendiente | recibido | omitido
  documento_id     uuid REFERENCES documentos(id) ON DELETE SET NULL,
  creado           timestamptz NOT NULL DEFAULT now(),
  UNIQUE (organizacion_id, catalogo_id)
);
ALTER TABLE documentos ADD FOREIGN KEY (solicitud_id) REFERENCES solicitudes_documento(id) ON DELETE SET NULL;

CREATE TABLE fragmentos (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  documento_id     uuid NOT NULL REFERENCES documentos(id) ON DELETE CASCADE,
  orden            int  NOT NULL,
  ubicacion        text,                   -- "pág. 3" | "hoja Ventas, filas 1-40"
  texto            text NOT NULL,
  embedding        vector(768)             -- ajustar a ALIX_EMBEDDINGS_DIM
);
CREATE INDEX ON fragmentos (organizacion_id);
CREATE INDEX ON fragmentos USING hnsw (embedding vector_cosine_ops);

CREATE TABLE datos_tabulares (
  id               bigserial PRIMARY KEY,
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  documento_id     uuid NOT NULL REFERENCES documentos(id) ON DELETE CASCADE,
  hoja             text,
  fila             jsonb NOT NULL
);
CREATE INDEX ON datos_tabulares (organizacion_id, documento_id, hoja);

CREATE TABLE respuestas_encuesta (
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  pregunta_id      text NOT NULL,
  valor            text NOT NULL,
  respondido_por   text,
  creado           timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organizacion_id, pregunta_id)
);

-- Entregables genéricos de cada fase: hallazgo, objetivo_negocio, brecha,
-- priorizacion, plan_trabajo, informe_valor, encuesta_completa...
CREATE TABLE registros (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  fase             int  NOT NULL,
  tipo             text NOT NULL,
  titulo           text NOT NULL,
  contenido        jsonb NOT NULL DEFAULT '{}',
  fuente           text NOT NULL,
  creado           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON registros (organizacion_id, fase, tipo);

CREATE TABLE requerimientos (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  fase             int  NOT NULL,
  pregunta         text NOT NULL,
  motivo           text,
  critico          boolean NOT NULL DEFAULT false,
  estado           text NOT NULL DEFAULT 'abierto',   -- abierto | resuelto | supuesto
  respuesta        text,
  creado           timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE iniciativas (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  titulo           text NOT NULL,
  descripcion      text,
  tipo             text NOT NULL,
  valor            int  NOT NULL CHECK (valor BETWEEN 1 AND 5),
  esfuerzo         int  NOT NULL CHECK (esfuerzo BETWEEN 1 AND 5),
  adopcion         int  NOT NULL CHECK (adopcion BETWEEN 1 AND 5),
  riesgo           int  NOT NULL CHECK (riesgo BETWEEN 1 AND 5),
  herramientas     text[],
  origen           text,                   -- brecha u objetivo que atiende
  puntaje          numeric,
  cuadrante        text,
  ola              int,
  estado           text NOT NULL DEFAULT 'propuesta', -- propuesta | aprobada | en_ejecucion | cerrada
  creado           timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE kpis (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  iniciativa_id    uuid REFERENCES iniciativas(id) ON DELETE SET NULL,
  nombre           text NOT NULL,
  unidad           text,
  linea_base       numeric NOT NULL,
  meta             numeric NOT NULL,
  frecuencia       text,
  creado           timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE mediciones (
  id               bigserial PRIMARY KEY,
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  kpi_id           uuid NOT NULL REFERENCES kpis(id) ON DELETE CASCADE,
  valor            numeric NOT NULL,
  fecha            date NOT NULL DEFAULT current_date,
  nota             text
);

CREATE TABLE aprobaciones_fase (
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  fase             int  NOT NULL,
  aprobado_por     text NOT NULL,
  comentario       text,
  fecha            timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organizacion_id, fase)
);

-- Consumo de tokens de conversación con ALIX (presupuesto mensual por plan)
CREATE TABLE consumo_tokens (
  id               bigserial PRIMARY KEY,
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  modelo           text NOT NULL,
  entrada          int  NOT NULL,
  salida           int  NOT NULL,
  cache_lectura    int  NOT NULL DEFAULT 0,
  cache_escritura  int  NOT NULL DEFAULT 0,
  creado           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON consumo_tokens (organizacion_id, creado);

CREATE TABLE mensajes (
  id               bigserial PRIMARY KEY,
  organizacion_id  uuid NOT NULL REFERENCES organizaciones(id) ON DELETE CASCADE,
  rol              text NOT NULL,          -- user | assistant
  contenido        jsonb NOT NULL,
  creado           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON mensajes (organizacion_id, id);
