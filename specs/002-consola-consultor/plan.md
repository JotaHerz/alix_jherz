# Plan 002 — Consola de ALIX para el consultor JHERZ (fases 1 y 2)

Spec: `spec.md` v0.1, aprobada por Jacob el 2026-11-08 · Estado: borrador ·
Decisiones: ADR-005 (consola en `/admin`, SSR y SSE) y ADR-006 (documentos en Postgres y búsqueda léxica).

## 1. Hechos de partida (verificados el 2026-11-08)

| Hecho | Cómo se verificó |
|---|---|
| Línea base: 1832 passed, 189 deselected, 1 xfailed (el de T04 de la spec 001) | `backend/.venv/Scripts/python -m pytest -q` |
| La consola actual (`app/api/consola.py`) no tiene sesión y solo se monta con `ALIX_HABILITAR_CONSOLA=true` | lectura de `app/main.py` |
| `/admin` tiene una sola cuenta (`ADMIN_HASH`, `ADMIN_CORREO`) con cookie `path=/admin`, `SameSite=Strict`, sin chequeo de `Origin` | `app/seguridad/sesion_admin.py`, `grep -n "Origin" app/api/admin.py` (sin resultados) |
| `conversar()` es síncrono, guarda el turno al final y corta el historial a 40 **mensajes**, lo que puede separar un `tool_use` de su `tool_result` | `app/agente/alix.py`, `Repositorio.historial` |
| `registrar_entregable` recibe `fuente` como texto libre y nada la valida. El cierre cuenta todos los registros | `app/agente/herramientas.py:214`, `Repositorio.conteos_fase` |
| `aprobar` y `solicitar_cierre_fase` no miran los requerimientos críticos abiertos, aunque el criterio de la fase 1 lo exige | `app/agente/estado.py`, `metodologia/fases/01-analisis-negocio.md` |
| La ingesta escribe el original, el `.md` y la ficha en `ALIX_DIR_DATOS`, y `leer_ficha`/`leer_seccion` los leen del disco | `app/ingesta/indexador.py:48-57`, `herramientas.py:_md` |
| El extra `embeddings` (`sentence-transformers`) no está en la imagen. La búsqueda y la ingesta fallarían en staging | `grep -n "sentence\|torch" Dockerfile backend/requirements.lock` (sin resultados) |
| `organizaciones` no distingue prueba de cliente | `migraciones/000_base.sql` |
| `evals/` tiene 1 caso sin documentos (marcados "por crear") y no tiene `correr.py` | `ls evals/casos`, `evals/README.md` |
| Staging en Render: API viva, con las variables de URL aún sin definir (spec 001, T07b) | `curl` del 2026-11-08 |

## 2. Arquitectura

Sin servicios nuevos. Todo vive en la misma API y la misma imagen (ADR-004, ADR-005).

```
 Navegador del consultor ── cookie alix_admin (path=/admin) ──►  API FastAPI (Render, alix-api)
                                                                  │
   /admin/organizaciones/ver ........ páginas Jinja2 (SSR)        ├── app/api/admin_consola.py   router (sesión + Origin)
   /admin/organizaciones/{id}/conversar  text/event-stream ◄──────├── app/consola/servicio.py    casos de uso (sin HTTP)
                                                                  ├── app/consola/turnos.py      hilo + cola + candado
                                                                  ├── app/agente/                ALIX (Claude + herramientas)
                                                                  ├── app/ingesta/               conversión → Markdown en BD
                                                                  └── app/rag/recuperador.py     léxico (por defecto) | semántico
                                                                        │
                                                                  Postgres 16 (alix-db): todo filtrado por organizacion_id
```

Módulos:
- **`app/consola/servicio.py`** (nuevo): lo que hoy hace `consola.py` sin HTTP, más lo que pide la spec
  (crear con tipo, ficha, resolver requerimiento, aprobar, eliminar prueba). Funciones pequeñas y tipadas.
  Lanza excepciones de dominio (`EncuestaIncompleta`, `OrganizacionBloqueada`, `CierreNoPermitido`…).
- **`app/consola/turnos.py`** (nuevo): `iniciar_turno(org_id, mensaje) -> Iterator[Evento]`. Toma el candado,
  lanza el hilo, entrega los eventos de la cola y libera el candado en `finally`, dentro del hilo.
- **`app/api/admin_consola.py`** (nuevo): un router incluido en `admin.router`, con la dependencia de sesión.
  Traduce las excepciones a 404, 409 o 422 y responde HTML o JSON según `Accept`, igual que `admin.py`.
- **`app/agente/alix.py`**: `conversar` acepta un `al_evento: Callable[[Evento], None]` y deja de
  guardar si hay error. El historial se corta por turnos.
- **`app/seguridad/origen.py`** (nuevo): dependencia que exige `Origin` o `Referer` igual a `ALIX_URL_PUBLICA`
  en todo POST de `/admin`.

## 3. Contrato de API (todo bajo `/admin`, con sesión)

Formularios HTML con `GET` y `POST`, como el resto de `/admin`. Con `Accept: application/json` se
responde JSON, para las pruebas y las evaluaciones.

| Método y ruta | Qué hace | REQ |
|---|---|---|
| `GET /organizaciones/ver` · `GET /organizaciones` | Lista con tipo, plan, fase, encuesta, cupo y consumo | 2.1 |
| `POST /organizaciones` | Crea con `nombre`, `sector`, `tipo` (`prueba`/`cliente`), sin plan | 3.1 |
| `GET /organizaciones/{id}/ver` · `GET /organizaciones/{id}` | Ficha: fase, faltantes, requerimientos, entregables con fuente, madurez, documentos, consumo | 2.2, 6.1, 6.2, 6.4, 8.1 |
| `GET /organizaciones/{id}/encuesta/ver` · `POST /organizaciones/{id}/encuesta` | Responder o completar la encuesta y ver el puntaje y la recomendación | 3.2, 3.3 |
| `POST /organizaciones/{id}/plan` | Elige el plan (409 si la encuesta está incompleta) y genera el plan documental | 3.4, 3.5 |
| `POST /organizaciones/{id}/documentos` | Carga multipart con `solicitud_id` opcional. 422 con motivo claro y 423 si es de cliente y D2 está abierta | 4.1, 4.2, 4.4 |
| `GET /organizaciones/{id}/conversacion/ver` | Historial del chat (solo bloques de texto y resumen de acciones) | 5.3 |
| `POST /organizaciones/{id}/conversar` | SSE: `inicio`, `herramienta {nombre, resumen}`, `respuesta {texto, acciones}`, `error {mensaje}`. 409 si hay un turno en curso. 423 si es de cliente y D2 está abierta | 5.1, 5.2, 5.5, 5.6, 5.7 |
| `POST /organizaciones/{id}/requerimientos/{rid}/resolver` | `accion=resolver` con `respuesta`, o `accion=supuesto` | 6.3 |
| `POST /organizaciones/{id}/fases/{fase}/aprobar` | Aprueba con la identidad de la sesión y un comentario opcional | 7.1–7.3, 1.3 |
| `POST /organizaciones/{id}/eliminar` | Solo `tipo=prueba` y con `confirmacion` igual al nombre. 409 si es de cliente | 10.1, 10.2 |

Sin sesión, responde 401 en JSON o redirige al login en HTML, como hoy. Con una organización inexistente,
responde 404 solo después de validar la sesión (REQ-1.1).

## 4. Modelo de datos (migración `002_consola.sql`)

```sql
ALTER TABLE organizaciones
  ADD COLUMN tipo text NOT NULL DEFAULT 'cliente' CHECK (tipo IN ('prueba','cliente')),  -- lo existente es cliente: lo seguro
  ADD COLUMN turno_desde timestamptz;                   -- candado del turno (ADR-005); NULL = libre

ALTER TABLE documentos
  ADD COLUMN markdown text, ADD COLUMN ficha text,      -- ADR-006
  ALTER COLUMN ruta DROP NOT NULL;                      -- sin original desde 002
-- md_ruta y ficha_ruta se conservan sin uso: borrarlas en 002 rompería el código hasta T02. Se borran en una migración posterior.

ALTER TABLE fragmentos
  ADD COLUMN tsv tsvector GENERATED ALWAYS AS (to_tsvector('spanish', texto)) STORED;
CREATE INDEX ON fragmentos USING gin (tsv);

ALTER TABLE registros
  ADD COLUMN fuente_ref jsonb,                          -- {tipo: documento|encuesta|consultor|sistema, documento_id?, fragmento_id?, seccion?, pregunta_id?}
  ADD COLUMN fuente_verificada boolean NOT NULL DEFAULT false;
UPDATE registros SET fuente_verificada = true WHERE tipo IN ('encuesta_completa','eleccion_plan','priorizacion','solicitud_cierre');

ALTER TABLE requerimientos
  ADD COLUMN atendido_por text, ADD COLUMN atendido timestamptz;

ALTER TABLE mensajes ADD COLUMN turno uuid;             -- agrupa un turno; el historial se corta por turnos
```

Staging no puede tener documentos: la carga solo existe en la consola vieja, que en Render está apagada
(`ALIX_HABILITAR_CONSOLA="false"` en `render.yaml`) (riesgo R4, cerrado en T01).

## 5. Flujos críticos

**Turno de conversación (REQ-5.x):**
1. El router valida la sesión, el `Origin`, que la organización exista y el bloqueo D2 (423).
2. `turnos.iniciar`: `UPDATE organizaciones SET turno_desde = now() WHERE id = $1 AND (turno_desde IS NULL OR
   turno_desde < now() - interval '10 minutes') RETURNING id`. Sin fila, responde 409 "ALIX está respondiendo".
3. Se valida el presupuesto mensual. Si está agotado, se emite `respuesta` con el aviso sin llamar a Claude (REQ-5.5).
4. El hilo corre `conversar(..., al_evento=cola.put)`. Por cada `tool_use` emite `herramienta` con un resumen
   **sin el contenido de los documentos**.
5. Si termina bien, guarda todos los mensajes del turno con el mismo `turno` en una transacción y emite `respuesta`.
   Si hay error de Claude o de red, no guarda mensajes, emite `error` y el navegador conserva el texto (REQ-5.6).
6. `finally`: `turno_desde = NULL`.

**Historial por turnos (REQ-5.4):** se toman los últimos N turnos completos (`ALIX_TURNOS_HISTORIAL`, por defecto 10),
no los últimos N mensajes. Un turno empieza siempre con un mensaje `user` de texto, así que el corte nunca separa
un `tool_use` de su `tool_result`. Los mensajes sin `turno` (anteriores a 002) cuentan como un turno cada uno.

**Fuente verificada (REQ-6.1, 6.2):** `registrar_entregable` recibe `fuente` como objeto. El ejecutor la verifica:
- `documento` exige un documento de la organización y una sección o fragmento existente.
- `encuesta` exige una `pregunta_id` respondida.
- `consultor` exige una cita textual que aparezca en un mensaje del consultor de esa organización.

Si no se verifica, se registra con `fuente_verificada=false` y se devuelve a ALIX un aviso para que corrija.
`conteos_fase` solo cuenta los registros verificados.

**Cierre de fase (REQ-7.x):** `estado.evaluar` recibe además los requerimientos críticos abiertos y los incluye en
`faltantes` como `requerimiento_critico`. `aprobar` exige `lista_para_cierre`, guarda `ADMIN_CORREO` y avanza.
`solicitar_cierre_fase` de ALIX usa la misma regla.

## 6. Pantallas (Jinja2, `admin_base.html.j2`)

- **Lista** (`admin_org_lista`): tabla con un enlace por organización y un formulario "Nueva organización de prueba".
  La opción "cliente" se muestra deshabilitada con la nota de D2.
- **Ficha** (`admin_org_ficha`):
  - Encabezado con fase, plan y consumo, con aviso al 80 %.
  - Pestañas sin JavaScript (anclas): Estado y cierre · Entregables · Requerimientos · Madurez · Documentos.
  - Cada entregable lleva su fuente. Si la fuente es un documento, el fragmento citado aparece en un `<details>`.
- **Encuesta** (`admin_org_encuesta`): formulario generado desde la encuesta, con las respuestas precargadas.
- **Conversación** (`admin_org_chat`): historial y un formulario. `chat.js` (unas 100 líneas, sin librerías) envía con `fetch`,
  lee el SSE con `ReadableStream`, muestra "ALIX está consultando: buscar_documentos…", deshabilita el envío durante el
  turno y restaura el texto si hay error.
- **Carga**: un formulario multipart con indicador "Procesando…". Sin JavaScript también funciona, con recarga de página.

Textos con trato de usted hacia el consultor, en el tono de la marca. Accesibilidad: etiquetas, `aria-live="polite"`
en el progreso del chat y foco al terminar.

## 7. Costo (HU-8)

`politicas/modelos.yaml` (nuevo, constitución, principio 1) guarda la tarifa en USD por millón de tokens (entrada, salida,
lectura y escritura de caché) por modelo, con `version`, `fecha` y `fuente`. La cifra se verifica al implementar contra la
página de precios de Anthropic; no se escribe de memoria. `costo_estimado(consumo, modelo)` es una función pura con pruebas.
Si el modelo configurado no está en el YAML, se muestra "costo no disponible" en lugar de inventarlo.

## 8. Evaluaciones (HU-9)

- `evals/casos/<caso>.yaml` agrega un `guion:` con los mensajes del consultor (fase 1 → cierre → fase 2 → cierre) y
  `esperado:` con hallazgos, brechas y requerimientos que debería pedir.
- Hay 3 casos de sectores distintos. Sus documentos son ficticios y se generan con un script versionado (HTML → PDF en la
  imagen de pruebas, y xlsx con openpyxl, que ya es dependencia principal del backend).
- `python -m evals.correr [--caso X] [--simulado]`: crea una base temporal (como `pytest -m db`), corre el guion con
  `servicio` y `turnos`, aprueba los cierres como consultor ficticio y calcula fidelidad, cobertura, método, tokens y costo.
  La cobertura compara con palabras clave normalizadas; el juicio fino lo hace Jacob. `--simulado` usa un cliente de
  Claude falso para probar el runner sin costo.
- La salida va a `evals/resultados/<fecha>-<caso>.json` (en `.gitignore`) y a un resumen en consola.

## 9. Estrategia de pruebas

| Nivel | Qué | Dónde |
|---|---|---|
| Unidad | Historial por turnos, verificación de fuente, `evaluar` con requerimientos, costo, bloqueo D2, eventos del turno | `tests/test_turnos.py`, `test_fuentes.py`, `test_estado.py`, `test_costo.py` |
| API sin BD | Las rutas de `/admin/organizaciones` sin sesión ⇒ 401. `Origin` ajeno ⇒ 403. Las rutas montadas se recorren automáticamente | `tests/test_admin_consola.py` |
| BD (`-m db`) | Aislamiento con 2 organizaciones (registros, fragmentos, búsqueda léxica, mensajes), candado concurrente, migración 002 dos veces, eliminar en cascada | `tests/test_consola_db.py`, `test_migrar.py` |
| Agente | `conversar` con cliente falso: corte por turnos válido, error sin guardar, presupuesto agotado sin llamada | `tests/test_alix.py` |
| E2E | Recorrido con Playwright contra la API real y un Claude falso: entrar, crear, encuesta, plan, carga, chat, aprobar. axe sin violaciones serias | `frontend/landing/e2e/consola.spec.ts`, reutilizando el arnés de `test:flujo` |
| Evaluación | 3 casos reales con Claude (cuestan dinero ⇒ ⛔ D4) | `python -m evals.correr` |

Ninguna prueba llama a Claude real. Las pruebas existentes de la consola vieja se migran al servicio antes de borrarla.

## 10. Seguridad y datos personales

- Sesión en todas las rutas, y `Origin` en todo POST de `/admin`, incluidos los existentes.
- Bloqueo D2 en el servicio, no en la plantilla: la carga y la conversación de una organización `cliente` responden 423.
  El valor se levanta con `ALIX_DATOS_REALES_HABILITADOS=true` solo cuando Jacob cierre D2.
- Logs: el filtro de `app/seguridad/logs.py` se extiende para no registrar cuerpos de `/admin/organizaciones/*`. Una prueba
  comprueba que un mensaje y un fragmento no aparecen en los logs.
- Los eventos SSE de herramienta llevan nombre y resumen (por ejemplo "leyó la sección «Procesos» de informe.pdf"),
  nunca el texto del documento.
- Sin originales en disco (ADR-006). Eliminar una organización de prueba borra todo en cascada.
- Los documentos y mensajes de organizaciones de prueba se envían a Anthropic. Por eso se usan solo con datos
  ficticios o de un piloto con autorización firmada (D2).

## 11. Hallazgos del código existente que afectan este plan

| Gravedad | Dónde | Qué | Se atiende en |
|---|---|---|---|
| Alta | `Repositorio.historial(limite=40)` | Puede separar un `tool_use` de su `tool_result`, y Claude rechaza la petición | T06 |
| Alta | `ingesta/embeddings.py` + Dockerfile | La búsqueda y la ingesta fallan en la imagen de producción | T03 |
| Alta | `indexador.py` | Los archivos en disco se pierden en cada despliegue de Render | T02 |
| Media | `herramientas.py` | Fuente libre sin verificar, que cuenta para el cierre | T04 |
| Media | `estado.py` | El cierre ignora los requerimientos críticos | T05 |
| Media | `consola.py` | `aprobado_por` lo envía el cliente | T05/T07 |
| Baja | `herramientas.py:48` | La descripción dice "búsqueda semántica" | T03 |

## 12. Riesgos

| # | Riesgo | Mitigación |
|---|---|---|
| R1 | La búsqueda léxica no basta para encontrar hallazgos | Las evaluaciones lo miden. El plan B queda escrito en ADR-006 |
| R2 | Los turnos superan los 60 s (p95) con 12 pasos de herramientas | El progreso por SSE mantiene informado al consultor. Se mide en T16 y se ajusta `ALIX_MAX_PASOS_HERRAMIENTAS` |
| R3 | Una carga grande de PDF o Excel supera los 512 MB | Se mide en T16 con el archivo más grande permitido por el plan Empresarial. Si no cabe, se baja el tope o se sube la instancia, con su costo |
| R4 | Staging ya tiene documentos con rutas a disco | Se comprueba con una consulta antes de T01. Hoy no se cargó ninguno |
| R5 | Costo de las evaluaciones reales sin presupuesto definido | ⛔ D4: no se corren con Claude real sin cifra |
| R6 | El hilo del turno queda colgado y el candado bloquea la organización | El candado vence a los 10 min. El hilo tiene un tiempo límite por llamada a Claude |
