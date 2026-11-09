# Tareas 002 — Consola de ALIX para el consultor JHERZ

Spec v0.1 (aprobada el 2026-11-08) · Plan: `plan.md` · ADR-005, ADR-006.
Una tarea por sesión. ⛔ = depende de una decisión abierta de la spec (D#) o de Jacob.
Orden: T01 → T02 → T03 → T04 → T05 → T06 → T07 → T08 → T09 → T10 → T11 → T12; T13 y T14 pueden ir en paralelo
desde T08; T15–T17 al final.

## Base de datos y motor

- [x] **T01 · Migración `002_consola.sql`** — REQ-3.1, 5.2, 5.4, 6.2, 6.3 · `backend/app/db/migraciones/002_consola.sql`, `tests/test_migrar.py`.
  Antes: consulta en staging `SELECT count(*) FROM documentos` (R4). Lo corre Jacob en el Shell, o lo verifico por la API si ya hay
  forma; si no es 0, parar y replantear.
  Hecho cuando: `migrar` dos veces en una base temporal (la segunda sin pendientes); prueba `-m db` que comprueba columnas, `CHECK` de
  `tipo`, índice GIN y el `UPDATE` de `fuente_verificada`; `pytest` y `pytest -m db` en verde.
  Evidencia 2026-11-08: `python -m pytest -q` → 1832 passed, 1 xfailed; `python -m pytest -m db -q` → 184 passed (5 nuevas en
  `tests/test_consola_db.py`, entre ellas la búsqueda en español "pedido digitar" ⇒ "pedidos … digitan" y el `UPDATE` aplicado sobre
  registros previos a 002). `python -m app.db.migrar` dos veces en la base local: "Aplicadas: 002_consola" y "Sin migraciones
  pendientes". R4 cerrado sin consultar staging: la carga solo existe en la consola vieja, apagada en Render. Cambio frente al plan:
  `md_ruta` y `ficha_ruta` no se borran en 002, para no romper el código antes de T02; se borran en una migración posterior.
  Ninguna prueba eliminada; dos ajustadas solo para listar `002_consola` entre las migraciones esperadas.

- [ ] **T02 · Documentos en Postgres, sin originales** — REQ-4.1, 10.1 · ADR-006 · `app/ingesta/indexador.py`, `app/agente/herramientas.py`
  (`_md`), `app/db/repositorio.py`, pruebas de ingesta.
  Hecho cuando: cargar un PDF y un Excel no crea archivos fuera de un directorio temporal (prueba con `tmp_path` vacío al final);
  `leer_ficha` y `leer_seccion` leen de la BD; duplicado por `sha256` sigue rechazado; pruebas en verde.

- [ ] **T03 · Búsqueda léxica por defecto** — NFR Memoria, ADR-006 · `app/rag/recuperador.py`, `app/ingesta/indexador.py`,
  `app/config.py` (`ALIX_BUSQUEDA`), descripción de `buscar_documentos`.
  Hecho cuando: con `ALIX_BUSQUEDA` sin definir, la ingesta no importa `sentence_transformers` (prueba que lo comprueba en
  `sys.modules`); `buscar` ordena por `ts_rank`, respeta el tope de tokens y filtra por organización (prueba `-m db` con 2
  organizaciones y la misma palabra); el modo semántico sigue funcionando donde el extra está instalado.

- [ ] **T04 · Fuente estructurada y verificada** — REQ-6.1, 6.2, regla 4 · `app/agente/herramientas.py`, `app/agente/fuentes.py`
  (nuevo), `Repositorio.registrar`/`conteos_fase`, `prompt_sistema.md`.
  Hecho cuando: pruebas por tipo de fuente (documento con sección existente/inexistente, documento de otra organización, pregunta
  respondida/no respondida, cita del consultor presente/ausente); un registro no verificado no cuenta en `conteos_fase`; los
  registros del sistema nacen verificados.

- [ ] **T05 · Cierre con requerimientos críticos y requerimientos atendidos** — REQ-6.3, 7.1–7.4, 1.3 · `app/agente/estado.py`,
  `app/consola/servicio.py` (nuevo: `aprobar_fase`, `atender_requerimiento`), `Repositorio`.
  Hecho cuando: pruebas de `evaluar` con requerimiento crítico abierto/resuelto/supuesto; aprobar sin cumplir ⇒ excepción con
  qué falta; la aprobación guarda la identidad recibida del llamador (nunca del cuerpo); ALIX no tiene herramienta que apruebe.

- [ ] **T06 · Turnos: historial por turnos, candado y eventos** — REQ-5.2, 5.4, 5.5, 5.6 · `app/agente/alix.py`,
  `app/consola/turnos.py` (nuevo), `Repositorio.historial`/`guardar_mensajes`.
  Hecho cuando: con cliente falso, un historial cortado nunca empieza en `tool_result` (prueba con 11 turnos que usan
  herramientas); un error de Claude a mitad no guarda mensajes y libera el candado; dos turnos simultáneos ⇒ el segundo recibe
  "en curso" (`-m db`); candado vencido se puede retomar; presupuesto agotado ⇒ sin llamada; eventos en orden
  `inicio → herramienta* → respuesta|error`.

## API y pantallas

- [ ] **T07 · Router `/admin/organizaciones` (JSON) y `Origin`** — REQ-1.1–1.3, 2.1, 2.2, 3.1–3.5, 4.1–4.4, 10.1, 10.2 ·
  `app/api/admin_consola.py`, `app/seguridad/origen.py`, `app/consola/servicio.py`, `app/config.py`
  (`ALIX_DATOS_REALES_HABILITADOS`).
  Hecho cuando: prueba que recorre **todas** las rutas montadas bajo `/admin` y exige 401 sin sesión (salvo login) y 403 con
  `Origin` ajeno en POST; 404 de organización solo con sesión; carga de cliente ⇒ 423; eliminar cliente ⇒ 409; eliminar
  prueba borra todo (`-m db`); aislamiento con 2 organizaciones en lista y ficha (`-m db`); el filtro de logs no
  registra cuerpos de `/admin/organizaciones/*` (prueba con un mensaje marcador).

- [ ] **T08 · Conversación por SSE** — REQ-5.1–5.7 · `app/api/admin_consola.py`, `app/consola/turnos.py`.
  Hecho cuando: con cliente falso, `POST .../conversar` entrega los eventos en formato SSE válido; 409 con turno en curso;
  423 con organización de cliente sin D2; desconectar el cliente no impide que el turno se guarde (prueba con hilo);
  ningún evento lleva texto de documentos (prueba con un fragmento marcador).

- [ ] **T09 · Pantallas de lista, ficha y encuesta** — HU-2, 3, 6, 7 · `app/api/plantillas/admin_org_*.html.j2`, enlace en
  `admin_base.html.j2`.
  Hecho cuando: pruebas de render (HTML contiene fase, faltantes, fuente y fragmento de un entregable, "fuente no verificable");
  aprobar desde el formulario redirige y muestra la fase siguiente; encuesta precargada desde una organización convertida.

- [ ] **T10 · Pantalla de conversación y carga** — HU-4, 5 · `admin_org_chat.html.j2`, `app/api/estaticos/chat.js`.
  Hecho cuando: E2E con Playwright contra la API real y Claude falso (arnés de `test:flujo`): entrar, crear organización de
  prueba, encuesta, plan, cargar PDF, conversar viendo el progreso, error con texto conservado, aprobar fase 1; axe sin
  violaciones serias en las 4 pantallas.

- [ ] **T11 · Costo estimado y aviso del 80 %** — REQ-8.1, 8.2 · `politicas/modelos.yaml`, `app/medicion/costo.py`, ficha.
  Antes: verificar la tarifa vigente en la página de precios de Anthropic y anotar fecha y URL en el YAML.
  Hecho cuando: pruebas de `costo_estimado` con caché; modelo ausente ⇒ "no disponible"; aviso visible al 80 %.

- [ ] **T12 · Retirar la consola sin autenticación** — REQ-1.2, ADR-005 · borrar `app/api/consola.py`, `app/main.py`,
  pruebas que la usaban, CLAUDE.md (regla 9 y tabla), ADR-003, README, `docs/arquitectura.md`.
  ⛔ D1: confirmar con Jacob antes de cambiar el texto de CLAUDE.md y, si hiciera falta, la constitución.
  Hecho cuando: `grep -rn "organizaciones/" backend/app` solo encuentra rutas bajo `/admin`; toda prueba de la consola vieja
  quedó migrada o justificada; suite completa en verde.

## Evaluaciones

- [ ] **T13 · Tres casos ficticios con documentos** — REQ-9.1 · `evals/casos/*.yaml`, `evals/casos/<caso>/`,
  `evals/generar_documentos.py`.
  Hecho cuando: 3 sectores distintos, cada uno con al menos 1 PDF y 1 Excel generados por script, encuesta completa, `guion`
  y `esperado`; los documentos se cargan sin error con los topes de su plan. Jacob revisa que los casos sean verosímiles.

- [ ] **T14 · `python -m evals.correr`** — REQ-9.2, 9.3 · `evals/correr.py`, `evals/metricas.py`, `.gitignore`.
  Hecho cuando: `--simulado` corre los 3 casos sin red y produce el reporte; pruebas de las métricas (fidelidad, cobertura,
  método) con registros construidos a mano; la base es temporal y se borra al terminar.

- [ ] **T15 · Corrida real de evaluaciones** — Criterio 1, indicador de éxito · ⛔ D4 (presupuesto) y `ANTHROPIC_API_KEY` de Jacob.
  Hecho cuando: reporte de los 3 casos con fidelidad, cobertura, tokens y costo; Jacob define con el primero qué es "útil".

## Cierre

- [ ] **T16 · Staging y medición** — NFR Tiempo, Memoria, Seguridad · ⛔ staging de la spec 001 terminado (T07b de 001).
  Hecho cuando: consola desplegada detrás de la sesión; pico de memoria cargando el PDF y el Excel más grandes del plan
  Empresarial; p95 de turno y primera señal medidos con un caso; rutas fuera de `/publico` y `/admin` siguen en 404.

- [ ] **T17 · Revisión y recorrido de Jacob** — Criterios 4 y 5 · agentes `revisor-codigo` y `revisor-datos-personales`.
  Hecho cuando: sin hallazgos altos abiertos; Jacob recorre un caso completo y lo aprueba.

## Trazabilidad REQ → tareas

| REQ | Tareas |
|---|---|
| 1.1, 1.2 | T07, T12, T16 |
| 1.3 | T05, T07 |
| 2.1, 2.2 | T07, T09 |
| 3.1 | T01, T07, T09 |
| 3.2–3.5 | T07, T09 |
| 4.1 | T02, T07, T10 |
| 4.2 | T07 (usa los topes existentes de `politicas/carga.yaml`) |
| 4.3 | T10 |
| 4.4 | T07 |
| 5.1 | T08, T10 |
| 5.2 | T01, T06, T08, T10 |
| 5.3 | T09, T10 |
| 5.4 | T01, T06 |
| 5.5, 5.6 | T06, T08, T10 |
| 5.7 | T08 |
| 6.1, 6.2 | T01, T04, T09 |
| 6.3 | T01, T05, T09 |
| 6.4 | T09 |
| 7.1–7.4 | T05, T09 |
| 8.1, 8.2 | T11 |
| 9.1 | T13 |
| 9.2, 9.3 | T14, T15 |
| 10.1, 10.2 | T02, T07 |
| NFR Aislamiento | T03, T07 |
| NFR Seguridad | T07, T08, T16 |
| NFR Tiempo, Memoria | T16 |
| NFR Costo | T11, T15 |
| NFR Accesibilidad | T10 |
| NFR Datos personales | T08, T17 (filtro de logs: T07) |
