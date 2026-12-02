# Tareas 001 — Diagnóstico de ALIX en la landing

Reglas: una tarea por sesión de Claude Code (`/implement T0X`), prueba primero, `pytest` en verde
antes de cerrar, sin pasar a la siguiente hasta que Jacob revise. Marca `[x]` al terminar y anota la evidencia.

Leyenda de bloqueo: ⛔ requiere decisión de la spec (D#) antes de empezar.

## Ola 0 — Base

- [x] **T00 · Repositorio y línea base** — copiar `_instalar-claude/` a `.claude/` (ver su LEEME.md); `git init`, primer commit, rama `feat/001-diagnostico-landing`; correr `pytest` y anotar el resultado; revisar `/hooks` y `/permissions`.
  Hecho cuando: commit inicial creado, 52 pruebas en verde anotadas aquí, hooks listados.
  Evidencia 2026-12-01: commit inicial en `main` (81 archivos), rama `feat/001-diagnostico-landing`;
  `python -m pytest -q` → 52 passed (Python 3.14, pandas 2.3.3: Smart App Control bloquea pandas 3.1.2).
  Hooks: PreToolUse `proteger_rutas.py` (bloquea `.env` y `datos/`, probado) y Stop `verificar_al_terminar.py` (probado, exit 0).
  Pendiente manual: revisar `/hooks` y `/permissions` en una sesión nueva de Claude Code.

## Ola 1 — Método y motor (puro, sin BD)

- [x] **T01a · Dimensión IA y gobierno de datos** (D1) — encuesta v2, rúbrica v2, ruta `ia_gobierno`, caso de evaluación con `ia_1..3`, `docs/proceso-carga-y-rutas.md` actualizado.
  Evidencia 2026-11-03: `python -m pytest -q` → 52 passed (5 nuevas en `test_recomendacion_plan.py`).
- [x] **T01b · Encuesta v3: contexto cerrado** — REQ-2.1, 2.2, 2.4 · `encuesta/madurez_digital.yaml` según plan §4 (sector, rol, objetivo, dolores, plazo).
  Evidencia 2026-12-01: `python -m pytest -q` → 54 passed, 1 xfailed (3 pruebas nuevas; el `xfail` estricto queda para T02).
  Encuesta v3: 24 preguntas (7 de contexto + 17 de escala); `GET /encuesta` → version 3. Caso `empresa_ficticia_01`: índice 1,85 (21/100), 7 rutas críticas, plan Profesional;
  `ia_gobierno` cae al 5.º lugar porque "Gerencia o dirección" activa `estrategia` por palabra clave: lo corrige T02 (plan §4 y §12).
  Pendiente de JHERZ: validar el mapeo `rutas_por_opcion`.
  Hecho cuando: 24 preguntas; pruebas de ALIX ajustadas sin bajar cobertura.
- [x] **T02 · Tipos `seleccion`/`multiple` y `obligatoria`** — REQ-2.4, 2.6 · `app/encuesta/puntuacion.py`, `app/rutas/criticidad.py`.
  Evidencia 2026-12-01: `python -m pytest -q` → 67 passed (13 nuevas; el `xfail` de T01b ahora es prueba normal en verde).
  `faltantes` respeta `obligatoria`; `validar` (nuevo) da errores por pregunta; `rutas_relevantes` usa `rutas_por_opcion` y palabras clave solo en `texto`.
  Hecho cuando: `faltantes` ignora opcionales; relevancia por mapeo de opciones; pruebas nuevas de dolores múltiples y de texto opcional.
- [x] **T03 · Motor: índice, nivel, fortalezas, bloqueantes y versiones** — REQ-4.1, 5.1a-c, 5.5, 5.6 · `app/diagnostico/motor.py`, `versiones.py`, `metodologia/catalogo/informe.yaml`.
  Hecho cuando: casos de referencia todo-1 → 0/Inicial, todo-5 → 100/Optimizado, mixto y `empresa_ficticia_01` (se le agregan `ctx_rol`, `ctx_plazo`, `ctx_dolores` e `ia_1..3`; el índice esperado se calcula a mano y se escribe en la prueba); dos corridas producen el mismo JSON.
  Evidencia 2026-12-01: `python -m pytest -q` → 81 passed (14 nuevas en `test_motor_diagnostico.py`). `empresa_ficticia_01`: índice 21, Inicial;
  fortalezas cultura y estrategia; bloqueantes procesos, datos, tecnología. `informe.yaml` en borrador (lo valida JHERZ). `rutas.yaml` no declara `version` (queda `null`, la huella sí lo distingue).
- [x] **T04 · Casos de uso, matriz y valor** — REQ-2.3, 5.1d-f, 5.2, 5.3 · `app/diagnostico/casos_uso.py`, `valor.py`, `metodologia/catalogo/casos_uso.yaml` (validado por JHERZ).
  Hecho cuando: pruebas de sector "Otro", sin dolores, todo-1 (solo habilitación), todo-5 (escalamiento), desempate; cada valor trae fórmula y supuestos; validador del catálogo (campos y rangos) en verde.
  Evidencia 2026-12-01: `python -m pytest -q` → 100 passed (19 nuevas en `test_casos_uso.py`). Catálogo 0.2-borrador: sectores y dolores con el texto exacto de la encuesta v3;
  reglas de selección (`seleccion:`) en el YAML. `empresa_ficticia_01`: 1.º Captura estructurada de pedidos (afinidad 6, victoria rápida, 80 h ≈ 2,8 M COP/mes).
  Pendiente de JHERZ: validar cifras del catálogo; `politica_uso_ia` vale 0 COP (el informe debe rotularlo como valor no monetario, T09).
- [x] **T05 · Lead score** ⛔D7 — REQ-7.1 · `politicas/lead_score.yaml`, `app/diagnostico/lead_score.py`.
  Hecho cuando: pesos suman 100; pruebas de extremos; cambiar un peso no exige tocar código.
  Evidencia 2026-12-01: `python -m pytest -q` → 111 passed (11 nuevas en `test_lead_score.py`). Extremos: 100 (51-200, Gerencia, 0–3 meses, nivel 2–3) y 16 (1-10, Otro, Sin definir, nivel 5).
  `diagnosticar` no incluye el lead score (interno); T08 llama a `lead_score.calcular` y lo guarda en su columna. Su versión sí entra en `versiones`. Valores por opción: borrador para JHERZ.

## Ola 2 — Backend público y administración

- [x] **T06 · Routers y consola apagada** — C8 · `app/main.py`, `app/api/{consola,publico,admin}.py`, `app/config.py`.
  Hecho cuando: con `ALIX_HABILITAR_CONSOLA=false`, `POST /organizaciones` responde 404; todas las pruebas existentes siguen en verde.
  Evidencia 2026-12-01: `python -m pytest -q` → 125 passed (14 nuevas en `test_routers.py`). `crear_app(habilitar_consola)`; consola movida tal cual a `app/api/consola.py`
  (incluye `/encuesta` y `/planes`); `publico` y `admin` montados vacíos (T08/T13). `ALIX_HABILITAR_CONSOLA` es `false` por defecto: en local va en `.env` (ver `.env.example`).
- [x] **T07 · Migración y repositorio público** — REQ-3.4, 5.6 · `app/db/migraciones/001_diagnostico_publico.sql`, `migrar.py`, `repositorio_publico.py`.
  Hecho cuando: `python -m app.db.migrar` es idempotente (2 corridas); pruebas `-m db` en verde con `docker compose up -d db`.
  Evidencia 2026-12-01: `pytest -q` → 125 passed, 7 skipped; `ALIX_DB_PRUEBAS_URL=… pytest -m db` → 7 passed (base temporal migrada desde cero y borrada). `python -m app.db.migrar` ×2 en la BD local:
  aplica `001_diagnostico_publico` y luego "ninguna". La BD local traía un esquema público anterior (no versionado, 8 tablas vacías, registros `000_base`/`001`/`002_consola`):
  se borró con aprobación del usuario; quedan sin uso las columnas `organizaciones.tipo/turno_desde` y `registros.fuente_ref/fuente_verificada` que agregó.
- [x] **T08 · `GET /publico/encuesta` y `POST /publico/diagnosticos`** — REQ-2.8, 3.1-3.8, 4.1, 5.5 · `app/api/publico.py`, `app/seguridad/{turnstile,limite}.py`.
  Hecho cuando: pruebas de 201, consentimiento ausente (422 con mensaje), correo inválido, campo trampa, Turnstile inválido, idempotencia (2 POST ⇒ 1 diagnóstico, 1 trabajo), límite por IP; respuesta < 3 s medida en prueba.
  Evidencia 2026-12-01: `pytest -q` → 153 passed, 7 skipped (28 nuevas en `test_api_publico.py`); `pytest -m db` → 8 passed (incluye el POST real contra Postgres: 201 → 409, 2 trabajos, evidencia).
  Textos de autorización en `politicas/consentimiento.yaml` (borrador, D8) y `GET /publico/consentimiento`; la evidencia guarda el texto del servidor. Validación antes de Turnstile y del límite.
- [ ] **T09 · Informe HTML → PDF** — REQ-5.1, 5.3, 5.7 · `app/informe/*`, `Dockerfile`.
  Hecho cuando: el HTML contiene las 9 secciones (a–i) y la palabra "orientativa" en cada valor; PDF generado en Docker; captura del PDF revisada por Jacob.
  Avance 2026-12-01 (falta solo la revisión de Jacob): local `pytest -q` → 161 passed, 10 skipped; Docker (`docker build --target pruebas -t alix-pruebas .` +
  `docker run --rm alix-pruebas python -m pytest -q`) → 163 passed, 8 skipped (las 2 de PDF en verde). PDF de `empresa_ficticia_01`: 4 páginas, 9 secciones.
  Fuente DejaVu Sans: bookworm no trae Montserrat (agregar los TTF si se quiere la tipografía de marca). WeasyPrint 70 exige `URLFetcher` como subclase.
- [ ] **T10 · Outbox, correo y notificación al administrador** ⛔D4 — REQ-5.4, 7.2 · `app/notificaciones/*`.
  Hecho cuando: con proveedor falso: 3 reintentos con espera creciente y luego `no_entregado` + aviso; con Resend en sandbox: correo real recibido (evidencia: captura).
  Avance 2026-12-01 (falta el envío real con captura): local `pytest -q` → 171 passed, 13 skipped; `-m db` → 11 passed (outbox real, `SKIP LOCKED`); Docker → 173 passed.
  Proveedor falso: 4 intentos con esperas 1/5/15 min → `informe_no_entregado` + segundo aviso al admin. Prueba real: `docker run --rm --env-file .env alix-pruebas python -m app.notificaciones.probar_envio TU_CORREO`.
- [x] **T11 · Agenda y recordatorio** ⛔D5 — REQ-6.1-6.3 · webhook en `publico.py`, tarea diaria en `worker.py`.
  Hecho cuando: firma inválida ⇒ 401; cita asociada al diagnóstico; recordatorio único solo con autorización comercial (prueba con reloj inyectado).
  Evidencia 2026-12-01: `pytest -q` → 189 passed, 17 skipped (18 nuevas en `test_agenda.py`); `-m db` → 15 passed (4 nuevas: cita por `uid`, recordatorio a los 3 días con reloj
  inyectado, único por índice de `002_recordatorio_unico.sql`, sin autorización/agendado/suprimido ⇒ nada). `migrar` ×2 en la BD local. Encabezado `X-Cal-Signature-256` [VERIFICAR en T21].
- [x] **T12 · Eventos del embudo** — REQ-9.1, 9.2 · `POST /publico/eventos`.
  Hecho cuando: tipos fuera de la lista ⇒ 422; prueba que verifica que no se guardan IP, correo ni nombre.
  Evidencia 2026-12-01: `pytest -q` → 202 passed, 18 skipped (13 nuevas en `test_api_publico.py`); `-m db` → 16 passed (1 nueva: la fila solo tiene
  tipo/sesión/sección/fecha, sin IP). Lista blanca del navegador: visita, inicio, abandono, registro_completado, clic_agendar; campos extra ⇒ 422;
  `seccion` solo admite títulos de la encuesta vigente (sin texto libre). "Informe entregado" y "sesión agendada" salen del servidor
  (`diagnosticos.estado_informe`, `citas`), no del navegador.
- [x] **T13 · Administración** — REQ-7.3, 7.4, 10.1, 10.2 · `app/api/admin.py`, `app/seguridad/sesion_admin.py`, vista mínima server-side.
  Hecho cuando: sin sesión ⇒ 401 en todo `/admin`; filtros probados; convertir crea organización con respuestas copiadas y `GET /organizaciones/{id}/recomendacion-plan` funciona sin repetir encuesta.
  Evidencia 2026-12-01: `pytest -q` → 252 passed, 20 skipped (50 nuevas en `test_admin.py`); `-m db` → 18 passed (2 nuevas: filtros SQL y conversión
  de punta a punta con `recomendacion-plan` vía la consola); Docker → 254 passed. API real: sin sesión 401, clave mala 401, entrada 303, salir ⇒ el token deja de servir.
  Sesión: token aleatorio en cookie `__Host-alix_admin` (HttpOnly, Secure, SameSite=Strict) y solo su sha256 en memoria (no se usa `SESION_SECRETO`:
  cerrar sesión la invalida de verdad; un reinicio pide entrar de nuevo). `ADMIN_USUARIO` + `ADMIN_HASH` (argon2, `python -m app.seguridad.sesion_admin`),
  5 intentos/15 min por IP, `/admin` con `no-store` y `DENY`. Vista: `/admin/` (filtros) y `/admin/panel/{id}` (detalle, PDF, convertir).
  Arreglo: `respuestas_encuesta` guardaba las listas como `str(lista)`; ahora van en JSON y se leen como lista (preguntas `multiple`).
- [x] **T14 · Derechos del titular** — REQ-8.1, 8.2.
  Hecho cuando: supresión borra PII de `prospectos`/`autorizaciones`, deja `diagnosticos.prospecto_id = NULL` y conserva respuestas; prueba en verde.
  Evidencia 2026-12-01: `pytest -q` → 281 passed, 24 skipped; `-m db` → 22 passed (4 nuevas: supresión real con 2 diagnósticos, sin conservar respuestas,
  rechazo/consulta no borran, correo sin registros); Docker → 283 passed. `POST /publico/derechos` (Turnstile, límite por IP, 202 igual exista o no el correo)
  encola `acuse_derechos` (radicado y plazo de ley, sin repetir el detalle) y `aviso_derechos` (sin correo). `/admin/derechos` + `/admin/panel-derechos`.
  Supresión aprobada: borra prospecto y autorizaciones, `prospecto_id = NULL`, quita respuestas `texto` (`ctx_dolor`), cancela informe/recordatorio pendientes.
  Política (borrador D8) en `consentimiento.yaml`: `supresion.conservar_respuestas_anonimizadas` y plazos 10/15 días hábiles.
  Por validar (D8): `solicitudes_titular` conserva correo y detalle como evidencia de la atención; si el diagnóstico ya se convirtió, la organización
  de ALIX (y su copia de `ctx_dolor`) no se toca; la respuesta final al titular la envía el administrador a mano.

## Ola 3 — Landing

- [ ] **T15 · Proyecto Astro y landing** ⛔D10 + repositorio de la landing actual — REQ-1.1-1.3 · `frontend/landing/` (usa la skill `frontend-design`). Conserva los contenidos y assets de la landing actual (logo, rostro-digital, contacto, Open Graph, color #02060d).
  Hecho cuando: secciones en el orden de REQ-1.1; botón visible sin desplazamiento en 360×640 y 1366×768 (captura Playwright); Lighthouse móvil LCP < 2,5 s.
- [ ] **T16 · Asistente del cuestionario** — REQ-2.1-2.8 · `src/components/diagnostico/*`.
  Hecho cuando: Vitest cubre avance, volver, obligatoria, recarga con estado y descarte por versión; ninguna pregunta escrita en el frontend.
- [ ] **T17 · Registro, consentimiento y resultado** — REQ-3.x, 4.1, 4.2, 6.1.
  Hecho cuando: casilla no premarcada; error de correo junto al campo; doble clic ⇒ un solo envío; radar SVG con 8 ejes; botón de agenda con datos prellenados.
- [ ] **T18 · Política de tratamiento de datos** ⛔D8 — REQ-1.3, 3.2, 8.1 · `src/pages/politica-datos.astro` con versión visible.
  Hecho cuando: texto aprobado por el responsable designado; la versión coincide con la que guarda el backend.

## Ola 4 — Verificación y salida

- [ ] **T19 · E2E y accesibilidad** — criterios de finalización · Playwright en 360 y 1366.
  Hecho cuando: flujo completo en verde con correo falso; sin errores en consola; contraste AA revisado.
- [ ] **T20 · Revisión de seguridad y datos personales** — NFR privacidad · subagentes `revisor-codigo` y `revisor-datos-personales`.
  Hecho cuando: sin hallazgos críticos ni altos abiertos; hallazgos anotados aquí.
- [ ] **T21 · Despliegue en staging** ⛔D3 — ADR-004.
  Hecho cuando: landing nueva como preview en Render (sin tocar el dominio), API en el contenedor, BD Supabase `sa-east-1` migrada, SPF/DKIM/DMARC verificados, demo completa con correo real y cita visible en `/admin`. **Producción solo con aprobación explícita de Jacob.**

## Trazabilidad

| REQ | Tareas | REQ | Tareas |
|---|---|---|---|
| 1.1–1.3 | T15, T18 | 6.1–6.3 | T11, T17 |
| 2.1–2.8 | T01a, T01b, T02, T08, T16 | 7.1–7.4 | T05, T10, T13 |
| 3.1–3.8 | T08, T17 | 8.1–8.2 | T14, T18 |
| 4.1–4.2 | T03, T08, T17 | 9.1–9.2 | T12, T16 |
| 5.1–5.7 | T03, T04, T09, T10 | 10.1–10.2 | T13 |
