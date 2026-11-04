# Tareas 001 — Diagnóstico de ALIX en la landing

Reglas: una tarea por sesión de Claude Code (`/implement T0X`), prueba primero, `pytest` en verde
antes de cerrar, sin pasar a la siguiente hasta que Jacob revise. Marca `[x]` al terminar y anota la evidencia.

Leyenda de bloqueo: ⛔ antes de empezar, confirma con Jacob la decisión de la spec (D#); el valor propuesto no se asume sin preguntar.

Orden de ejecución: T00 → **T02 → T01b** → T03 → T04 → T05 → T06 → T07 → T07b → T08 → T09 → T10 → T13 → T14 → T11 → T12 → T16 → T17, con T15 y T18 en paralelo → T19 → T20 → T21. T02 va antes que T01b porque da soporte en código a lo que el YAML v3 declara; sus pruebas usan una encuesta sintética.

## Ola 0 — Base

- [x] **T00 · Repositorio y línea base** — copiar `_instalar-claude/` a `.claude/` (ver su LEEME.md); crear `backend/.venv` e instalar extras; correr `pytest` y anotar el resultado; revisar `/hooks` y `/permissions`.
  Hecho cuando: `.venv` creado, salida real de `pytest` anotada aquí (sin número fijado de antemano), hooks listados y el hook falla si falta pytest.
  Evidencia 2026-11-03: repositorio creado (línea base `b1986af`) en la rama `feat/001-diagnostico-landing`; `.claude/` instalado; `backend/.venv` con Python 3.14.3 y extra `dev`; `python -m pytest -q` → 52 passed in 46.58s. Hooks configurados: `PreToolUse` (Edit, Write, MultiEdit, NotebookEdit) → `proteger_rutas.py`, probado: bloquea `.env`, `.env.local`, `datos/` y `.git/`, y deja pasar `.env.example` y `specs/`; `Stop` → `verificar_al_terminar.py`, probado: falla si falta pytest o si las pruebas fallan.
  Cerrada por Jacob el 2026-11-03.

## Ola 1 — Método y motor (puro, sin BD)

- [x] **T01a · Dimensión IA y gobierno de datos** (D1) — encuesta v2, rúbrica v2, ruta `ia_gobierno`, caso de evaluación con `ia_1..3`, `docs/proceso-carga-y-rutas.md` actualizado.
  Evidencia 2026-11-03: `python -m pytest -q` → 52 passed (5 nuevas en `test_recomendacion_plan.py`).
- [x] **T02 · Tipos, `obligatoria`, `publica`, relevancia y respuestas múltiples** — REQ-2.4, 2.6, 2.10 · `app/encuesta/puntuacion.py`, `app/rutas/criticidad.py`, `app/main.py`, `app/db/repositorio.py`, `app/agente/herramientas.py` (mismo fallo de `completa` en `ver_madurez`).
  Hecho cuando: prueba parametrizada por opción contra la tabla del plan §4; sector, tamaño, rol y plazo no alteran ninguna ruta (incluido "Manufactura"); las palabras clave solo aplican a `ctx_dolor`; `faltantes` ignora opcionales; `completa` es verdadero con la encuesta completa desde `desde_respuestas`; respuestas múltiples hacen ida y vuelta como JSON; hay una función que filtra preguntas no públicas.
  Evidencia 2026-11-03: `python -m pytest -q` → 98 passed (46 nuevas en `tests/test_encuesta_tipos.py`). La ida y vuelta se probó con una conexión falsa; contra Postgres real queda para T07 (`-m db`).
- [x] **T01b · Encuesta v3: contexto cerrado** — REQ-2.1, 2.2, 2.4 · `encuesta/madurez_digital.yaml` según plan §4 (sector, rol, objetivo, dolores, plazo; opciones `{id, etiqueta, rutas}`; `ctx_dolor` no pública; `ctx_dolores` opcional). Actualiza también `docs/proceso-carga-y-rutas.md` (conteo de preguntas y texto sobre relevancia), `docs/implementacion/prompts-claude-code.md` (T01 → T01b/T02) y el comentario de `politicas/carga.yaml` sobre documentos necesarios, que contradice el código.
  Hecho cuando: 24 preguntas, 23 públicas; cada `id` de sector y dolor coincide con el catálogo y cada ruta existe en `rutas.yaml` (prueba); ninguna prueba eliminada o debilitada sin reemplazo.
  Evidencia 2026-11-03: `python -m pytest -q` → 142 passed (44 nuevas en `tests/test_encuesta_v3.py`). Ninguna prueba eliminada; en `test_recomendacion_plan.py` cambian la versión esperada (2 → 3), el nombre de esa prueba y el fixture `_respuestas`, que ahora usa ids y las preguntas nuevas. También se corrigió el comentario de `metodologia/rutas.yaml` sobre relevancia.
- [x] **T03 · Motor: índice, nivel, fortalezas, bloqueantes y versiones** — REQ-4.1, 5.1a-c, 5.5, 5.6 · `app/diagnostico/motor.py`, `versiones.py`, `metodologia/catalogo/informe.yaml`; agrega `version` a `rutas.yaml`, `rubricas/priorizacion.yaml` y `carga.yaml`.
  Hecho cuando: casos de referencia todo-1 → 0/Inicial, todo-5 → 100/Optimizado sin bloqueantes y con el mensaje "sin bloqueantes significativos", borde 2,98 → 49/nivel 2, mixto definido en la prueba (`ia_*` en 4, resto en 2) y `empresa_ficticia_01` migrado a v3 (se le agregan `ctx_sector`, `ctx_tamano`, `ctx_rol`, `ctx_plazo`, `ctx_dolores`; `ctx_objetivo` pasa a un `id` válido; el índice esperado se calcula a mano y se escribe en la prueba); orden estable de fortalezas; dos corridas producen el mismo JSON; `versiones` trae `version` + `sha256[:12]` de los archivos existentes. La prueba de las 8 entradas se cierra en T05, cuando existe `lead_score.yaml`.
  Evidencia 2026-11-03: `python -m pytest -q` → 997 passed (855 nuevas en `tests/test_motor_diagnostico.py`, de las cuales 802 recorren `g` de 1,00 a 5,00). `empresa_ficticia_01` da g = 1,85, índice 21, nivel 1. Ninguna prueba eliminada ni modificada. Fuera de la lista: `app/metodologia.py` gana `catalogo_informe()`. `informe.yaml` queda como borrador para validar por JHERZ; su hoja de ruta y su checklist aún no los consume el código.
- [ ] **T04 · Casos de uso, matriz y valor** — REQ-2.3, 5.1d-f, 5.2, 5.3 · `app/diagnostico/casos_uso.py`, `valor.py`, `metodologia/catalogo/casos_uso.yaml` (bloque `seleccion:`; validado por JHERZ).
  Hecho cuando: pruebas de sector "Otro", sin dolores, todo-1 (ningún caso tipo `ia` y ≥ 1 de habilitación), todo-5 (ningún caso de habilitación), desempate; afinidad por coincidencia directa de `dolores`; pesos, desempate y rango leídos de `seleccion:`; cada valor trae fórmula y supuestos; validador del catálogo (campos, rangos y ≥ 3 candidatos por sector y nivel) en verde; `casos_uso.yaml` registra quién validó y la fecha.
  Evidencia 2026-11-03: `python -m pytest -q` → 1214 passed, 1 xfailed (218 nuevas en `tests/test_casos_uso.py`; ninguna eliminada ni modificada). **Abierta: falta la validación de JHERZ**, único criterio sin cumplir. `casos_uso.yaml` sigue en `validacion.estado: pendiente` y `test_el_catalogo_registra_quien_valido_y_la_fecha` está en `xfail` estricto. Para cerrar: llenar `validacion:`, subir `version`, quitar la marca `xfail` y marcar `[x]`. Fuera de la lista: `app/diagnostico/motor.py` (conecta casos, matriz y valor) y `app/metodologia.py` (`catalogo_casos_uso()`). Para T09/T10: si `valor_mes` es 0 (`politica_uso_ia`, sale en 1117 de 1850 perfiles de muestra), mostrar "reduce riesgo, sin ahorro directo", no $0.
- [x] **T05 · Lead score** — REQ-7.1 · `politicas/lead_score.yaml`, `app/diagnostico/lead_score.py`.
  Hecho cuando: el YAML trae tamaño 25, rol 25, plazo 25, madurez 15 y `correo_verificado` 10, y suman 100; pruebas de extremos; prueba "verificar suma exactamente el peso configurado", incluso con otro peso en el YAML de prueba; una prueba cambia un peso en el YAML de prueba y el resultado cambia sin tocar código; `versiones` trae las 8 entradas.
  Evidencia 2026-11-03: `python -m pytest -q` → 1251 passed, 1 xfailed (37 nuevas en `tests/test_lead_score.py`; ninguna eliminada ni modificada; el xfail es el de T04). Extremos: 6 y 90 sin verificar, 16 y 100 verificado. Luego Jacob cambió los rangos de `ctx_tamano` y sus factores (C36; encuesta v4, `carga.yaml` v2, catálogo 0.3-borrador): `python -m pytest -q` → 1237 passed, 1 xfailed; bajan 15 porque una prueba recorre los casos del catálogo por tamaño (15 casos × 1 rango menos) y se suma 1 nueva. Se modificaron pruebas solo para usar los rangos y cifras nuevos, sin debilitarlas. **Por revisar:** los factores de rol, plazo y madurez son una propuesta; los valores de catálogo y plan mínimo de los rangos nuevos salen de 1-10, 51-200 y 201-1000. Fuera de la lista: `app/diagnostico/motor.py` (`lead_score_inicial`, `peso_correo_verificado`), `app/metodologia.py` (`politica_lead_score()`), `app/diagnostico/versiones.py` (un archivo faltante ahora es un error, no una entrada omitida) y `app/diagnostico/casos_uso.py` (`ids_opciones` pasa a ser público). Para T08: `Diagnostico` trae esos dos campos internos, así que la respuesta pública no puede serializarlo completo. El validador de la política solo corre en las pruebas, igual que el del catálogo.

## Ola 2 — Backend público y administración

- [ ] **T06 · Routers y superficie de producción** — C8, C21 · `app/main.py`, `app/api/{consola,publico,admin}.py`, `app/config.py`.
  Hecho cuando: con `ALIX_HABILITAR_CONSOLA=false` o sin definir, solo responden `/publico/*` (incluido `/publico/salud`) y `/admin/*`; una prueba con `TestClient` da 404 en `/organizaciones`, `/salud`, `/planes`, `/encuesta`, `/docs` y `/openapi.json`; todas las pruebas existentes siguen en verde.
- [ ] **T07 · Migración y repositorio público** — REQ-3.4, 3.9, 5.6 · `app/db/migraciones/{000_base,001_diagnostico_publico}.sql`, `migrar.py`, `repositorio_publico.py`, `docker-compose.yml`, `backend/pyproject.toml`.
  Hecho cuando: marcadores `db` y `pdf` registrados; `docker-compose.yml` no monta `esquema.sql`; `migrar.py` crea `migraciones` y las extensiones `vector`, `pgcrypto` y `citext` quedan creadas por `000_base.sql`; desde una BD vacía `python -m app.db.migrar` es idempotente (2 corridas); pruebas `-m db` en verde con `docker compose up -d db`.
- [ ] **T07b · Migrar contra Supabase de desarrollo** ⛔D3 — C31 · proyecto nuevo de desarrollo; no usar los 3 proyectos pausados ajenos a ALIX.
  Hecho cuando: `python -m app.db.migrar` corre dos veces desde vacío en Supabase con modo sesión o `prepare_threshold=None`; las tres extensiones están disponibles; el modo elegido queda anotado en ADR-004.
- [ ] **T08 · `GET /publico/encuesta`, `GET /publico/autorizacion` y `POST /publico/diagnosticos`** — REQ-2.8, 2.9, 3.1-3.11, 4.1, 5.5 · `app/api/publico.py`, `app/seguridad/{turnstile,limite}.py`, `politicas/autorizacion.yaml`. Antes de empezar: resolver [VERIFICAR en la doc de Render] sobre `X-Forwarded-For`.
  Hecho cuando: pruebas de 201, consentimiento ausente (422 con mensaje), correo inválido, campo trampa, Turnstile inválido, idempotencia (2 POST ⇒ 1 diagnóstico, 1 trabajo, y el segundo no gasta token de Turnstile), hash distinto ⇒ 422, `ctx_dolor` en el envío ⇒ 422, encuesta sin `ctx_dolor` ni `rutas:`, 4.º diagnóstico del correo en 24 h ⇒ 429, `prospectos` sin sobrescribir, snapshot guardado, texto de autorización resuelto en el servidor, límite por IP con cabeceras falsificadas. Los < 3 s se miden en T21.
- [ ] **T09 · Informe HTML → PDF** — REQ-5.1, 5.3, 5.7 · `app/informe/*`, `Dockerfile`.
  Hecho cuando: el HTML contiene `data-seccion="a"…"i"` y la palabra "orientativa" en cada valor; todo-5 muestra "sin bloqueantes significativos"; PDF generado en Docker; captura del PDF revisada por Jacob.
- [ ] **T10 · Outbox, correo, rebote y notificación al administrador** ⛔D4 — REQ-5.1, 5.4, 5.8, 5.9, 5.10, 6.4, 7.2 · `app/notificaciones/*`, `app/seguridad/enlaces.py`, `POST /publico/correo/webhook`, `GET` y `POST /publico/envios/detener/{token}`. Antes de empezar: resolver [VERIFICAR en Resend].
  Hecho cuando: con proveedor falso: 3 reintentos con espera creciente y luego `no_entregado` + aviso; reserva de 10 min en transacción corta, con PDF y envío fuera; una reserva vencida se retoma con la misma clave de idempotencia (id del trabajo); rebote firmado ⇒ `no_entregado` + aviso, firma inválida ⇒ 401; `enviado` guardado y prueba del cálculo del p95; el correo del informe lleva PDF adjunto y los botones firmados "Agendar", "No lo solicité / eliminar mis datos" y, solo con la finalidad 2, "Confirmar suscripción"; no existe informe en línea; cada correo trae "si no lo solicitaste"; el recordatorio y los de la finalidad 2 traen el enlace para detener los envíos; un GET a ese enlace no detiene nada, el POST sí y no verifica el correo; enlace alterado o vencido rechazado; la notificación al administrador lleva el lead score inicial; `trabajos.payload` sin datos personales; con Resend en sandbox: correo real recibido (evidencia: captura).
- [ ] **T11 · Agenda y recordatorio** ⛔D5 — REQ-5.10, 6.1-6.4 · webhook y `GET`/`POST /publico/agendar/{token}` en `publico.py`, tarea diaria en `worker.py`.
  Hecho cuando: firma inválida ⇒ 401; cita asociada al diagnóstico; un GET al enlace de agendar no cambia el estado; "Confirmar y agendar" verifica el correo, suma el peso guardado al lead score actual sin cambiar el inicial, y redirige a Cal.com; repetirlo no suma de nuevo; recordatorio único con o sin correo verificado, y ninguno con los envíos detenidos (prueba con reloj inyectado).
- [ ] **T12 · Eventos del embudo** — REQ-9.1, 9.2 · `POST /publico/eventos`.
  Hecho cuando: tipos fuera de la lista ⇒ 422; prueba que verifica que no se guardan IP, correo ni nombre.
- [ ] **T13 · Administración** — REQ-7.3, 7.4, 10.1, 10.2 · `app/api/admin.py`, `app/seguridad/sesion_admin.py`, vista mínima server-side.
  Hecho cuando: sin sesión ⇒ 401 en todo `/admin` salvo el inicio de sesión; filtros probados; `/admin` muestra y filtra por el lead score actual; con la consola apagada, convertir crea organización con respuestas copiadas, incluidas las múltiples, y `GET /admin/diagnosticos/{id}` trae la recomendación de plan sin repetir encuesta.
- [ ] **T14 · Derechos del titular y suscripción** — REQ-3.5, 5.10, 8.1, 8.2 · `POST /publico/derechos`, `GET` y `POST` de confirmación de derechos y contenido y de `/publico/derechos/eliminar/{token}`, `POST /admin/derechos/{id}/resolver`.
  Hecho cuando: un GET a los enlaces de confirmación no cambia ningún estado; una solicitud sin POST de confirmación no llega al administrador y ese POST no altera el lead score; la respuesta no revela si el correo existe; el POST de "No lo solicité / eliminar mis datos" crea la solicitud de supresión, detiene los envíos y no altera el lead score; doble opt-in probado: sin "Confirmar suscripción" no hay contenido ni ofertas, y ese POST verifica el correo y suma el peso guardado una sola vez; la supresión borra filas de `prospectos`, `autorizaciones` y `registros_diagnostico`, deja `diagnosticos.prospecto_id = NULL` y `hash_cuerpo = NULL`, conserva hash del correo y fecha de la solicitud atendida, y una prueba recorre todas las tablas, incluido `trabajos.payload`, sin hallar datos del titular. [VALIDAR LEGAL D8]

## Ola 3 — Landing

- [ ] **T15 · Proyecto Astro y landing** ⛔D10 + repositorio de la landing actual — REQ-1.1-1.3 · `frontend/landing/` (usa la skill `frontend-design`). Conserva los contenidos y assets de la landing actual (logo, rostro-digital, contacto, Open Graph, color #02060d).
  Hecho cuando: secciones en el orden de REQ-1.1; botón visible sin desplazamiento en 360×640 y 1366×768 (captura Playwright); Lighthouse en preview de Render, perfil móvil, 3 corridas, mediana de LCP < 2,5 s.
- [ ] **T16 · Asistente del cuestionario** — REQ-2.1-2.8 · `src/components/diagnostico/*`.
  Hecho cuando: Vitest cubre avance, volver, obligatoria, `ctx_dolores` sin selección, recarga con estado y descarte por versión; ninguna pregunta escrita en el frontend.
- [ ] **T17 · Registro, consentimiento y resultado** — REQ-3.x, 4.1, 4.2, 6.1.
  Hecho cuando: casillas no premarcadas y separadas para las dos finalidades, con el texto servido por la API; error de correo junto al campo; doble clic ⇒ un solo envío; radar SVG con 8 ejes; 0 a 3 bloqueantes, con su mensaje cuando no hay; botón de agenda con datos prellenados, que no verifica el correo.
- [ ] **T18 · Política de tratamiento de datos** ⛔D8 — REQ-1.3, 3.2, 8.1 · `src/pages/politica-datos.astro` con versión visible; textos finales de las finalidades 1 y 2 en `politicas/autorizacion.yaml`.
  Hecho cuando: texto aprobado por el responsable designado, con los puntos [VALIDAR LEGAL D8] resueltos; la versión coincide con la que guarda el backend.

## Ola 4 — Verificación y salida

- [ ] **T19 · E2E, accesibilidad y usabilidad** — criterios de finalización · Playwright en 360 y 1366.
  Hecho cuando: flujo completo en verde con correo falso; sin errores en consola; `@axe-core/playwright` sin violaciones serias; prueba con 3 personas cronometrada (≤ 10 min); LCP de `/diagnostico` < 2,5 s con el método de T15.
- [ ] **T20 · Revisión de seguridad y datos personales** — NFR privacidad · subagentes `revisor-codigo` y `revisor-datos-personales`.
  Hecho cuando: sin hallazgos críticos ni altos abiertos; hallazgos anotados aquí; prueba de logs sin datos personales ni tokens de enlaces en verde.
- [ ] **T21 · Despliegue en staging** ⛔D3 — ADR-004.
  Hecho cuando: landing nueva como preview en Render (sin tocar el dominio), API en el contenedor, BD Supabase `sa-east-1` migrada, SPF/DKIM/DMARC verificados, resultado < 3 s medido contra Postgres real, demo completa con correo real y cita visible en `/admin`. **Producción solo con aprobación explícita de Jacob.**

## Trazabilidad

| REQ | Tareas | REQ | Tareas |
|---|---|---|---|
| 1.1–1.3 | T15, T18 | 6.1–6.4 | T10, T11, T17 |
| 2.1–2.10 | T01a, T01b, T02, T08, T16 | 7.1–7.4 | T05, T10, T11, T13, T14 |
| 3.1–3.11 | T07, T08, T14, T17 | 8.1–8.2 | T14, T18 |
| 4.1–4.2 | T03, T08, T17 | 9.1–9.2 | T12, T16 |
| 5.1–5.10 | T03, T04, T09, T10, T11, T14 | 10.1–10.2 | T13 |
