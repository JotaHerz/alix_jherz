# Plan 001 — Diagnóstico de ALIX en la landing de JHERZ.TECH

Spec: `spec.md` v0.2 · Estado: borrador · Decisiones: ADR-003 (diagnóstico público) y ADR-004 (despliegue y servicios).

## 1. Hechos de partida (verificados el 2026-11-03)

- El backend de ALIX existe (FastAPI, Postgres + pgvector). Tras agregar la dimensión IA (2026-11-03): **52 pruebas en verde** (Python 3.13, extras `dev`).
- El motor que necesita la landing ya es **puro** (sin BD): `puntuar`, `calcular_rutas`, `recomendar_plan` y `desde_respuestas` en `app/rutas/criticidad.py`; `priorizar` en `app/portafolio/priorizacion.py`.
  Con el caso `empresa_ficticia_01` (con `ia_1..3` = 1, 1, 2) da índice 1,85 (21/100), 7 rutas críticas e `ia_gobierno` entre las 4 primeras; plan recomendado Profesional.
- La landing actual de `jherz.tech` corre en **Render** y es una página estática "en construcción" (correo, WhatsApp y el método J-H-E-R-Z); DNS del dominio en Google. Su código no está en esta carpeta. No hay git aquí. En Supabase hay 3 proyectos pausados ajenos a ALIX.
- Las rutas `/organizaciones/...` no tienen autenticación.

## 2. Arquitectura

Monolito modular: un backend FastAPI con tres routers y una landing estática.

```
 jherz.tech (Render Static Site, Astro)                  api.jherz.tech (Render Web Service, Docker)
 ┌───────────────────────────────────┐   HTTPS/CORS     ┌──────────────────────────────────────────────┐
 │ /            landing (REQ-1)      │ ───────────────► │ /publico/*  encuesta, diagnosticos, eventos, │
 │ /diagnostico isla React (REQ-2..4)│                  │             derechos, webhook agenda          │
 │ /politica-datos                   │                  │ /admin/*    login, leads, convertir (REQ-7,10)│
 └───────────────────────────────────┘                  │ /organizaciones/*  consola ALIX (APAGADA en   │
        │ Turnstile (anti-bot)                          │             prod hasta feature 002)           │
        │ Cal.com embed (agenda)                        │                                              │
                                                        │ app/diagnostico  motor puro (sin BD)         │
                                                        │ app/informe      Jinja2 → HTML → PDF          │
                                                        │ app/notificaciones outbox + Resend            │
                                                        └───────────────┬──────────────────────────────┘
                                                                        │ Postgres 16 + pgvector (Supabase sa-east-1)
```

Atributos que mandan: privacidad (Ley 1581), conversión (LCP, ≤10 min), mantenibilidad del modelo (YAML), costo bajo.

## 3. Estructura de carpetas (nuevo en **negrita**)

```
alix/
├── **specs/**  constitution.md · 001-diagnostico-landing/{spec,plan,tasks}.md
├── encuesta/madurez_digital.yaml          # v2: sector/rol/plazo cerrados, dolores multi, IA (D1)
├── metodologia/
│   ├── rubricas/madurez.yaml              # + version, + dimensión ia_gobierno
│   ├── rutas.yaml                         # + ruta ia_gobierno
│   └── **catalogo/** casos_uso.yaml · informe.yaml (textos, 30-60-90, checklist)
├── politicas/ carga.yaml · **lead_score.yaml**
├── backend/app/
│   ├── main.py                            # solo arma la app e incluye routers
│   ├── **api/** consola.py (endpoints actuales) · publico.py · admin.py
│   ├── **diagnostico/** motor.py · casos_uso.py · valor.py · lead_score.py · versiones.py
│   ├── **informe/** contexto.py · render.py · plantillas/informe.html.j2 · radar.py
│   ├── **notificaciones/** correo.py · outbox.py · worker.py
│   ├── **seguridad/** turnstile.py · limite.py · sesion_admin.py
│   └── db/ esquema.sql · **migraciones/** 001_diagnostico_publico.sql · **migrar.py** · **repositorio_publico.py**
├── backend/tests/ **test_motor_diagnostico.py · test_api_publico.py · test_outbox.py · test_admin.py**
├── frontend/**landing/**  (Astro + isla React + TypeScript; Vitest; Playwright)
└── **Dockerfile** (backend, incluye librerías de WeasyPrint)
```

## 4. Cambios al método (datos, no código)

**Hecho (2026-11-03, D1):** encuesta `version: 2` con la sección "IA y gobierno de datos" (`ia_1..ia_3`), rúbrica `version: 2` con `ia_gobierno` y ruta `ia_gobierno` en `rutas.yaml` (palabras clave sin la cadena suelta "ia", porque la coincidencia es por subcadena). 5 pruebas nuevas.

**Hecho (2026-12-01, T01b):** encuesta `version: 3` con el contexto cerrado. Tipos `seleccion | multiple | texto` y `obligatoria` (por defecto `true`); el soporte en código es T02:

| id | Tipo | Cambio |
|---|---|---|
| ctx_sector | seleccion | Salud, Comercio y distribución, Manufactura, Servicios profesionales, Educación, Financiero y seguros, Sector público, Agro, Tecnología, Otro |
| ctx_tamano | seleccion | sin cambio |
| ctx_rol | seleccion (nuevo) | Gerencia o dirección, Líder de área, Tecnología, Operaciones, Otro |
| ctx_objetivo | seleccion (antes texto) | Reducir costos operativos, Crecer en ventas, Mejorar la experiencia del cliente, Decidir con datos, Cumplimiento y control de riesgos — cada opción con `rutas:` |
| ctx_dolores | multiple 0–3 (nuevo) | Atención al cliente; Pedidos y ventas; Facturación y cartera; Reportes e indicadores; Gestión documental; Inventario y compras; Talento humano y nómina; Agendamiento y citas — cada opción con `rutas:` |
| ctx_dolor | texto, `obligatoria: false`, máx. 280 | se conserva para ALIX (palabras clave) |
| ctx_plazo | seleccion (nuevo) | 0–3 meses, 3–6 meses, 6–12 meses, Sin definir |
| ia_1..ia_3 | escala, `ia_gobierno` | ya agregadas (v2) |

Total tras T01: 7 de contexto + 17 de escala = 24 (REQ-2.2).

**Formato (T01b):** `opciones` es siempre una lista de textos; el mapeo va aparte en `rutas_por_opcion: {opción: [rutas]}` (mapeo propuesto, lo valida JHERZ). `multiple` usa `min`/`max`; `texto` usa `max_caracteres`.

**Relevancia por mapeo (hecho 2026-12-01, T02, `rutas_relevantes`):** `calcular_rutas` marca `relevante` si una opción elegida en `ctx_objetivo`/`ctx_dolores` declara la ruta (`rutas_por_opcion`) **o** si una respuesta de tipo `texto` (`ctx_dolor`) contiene palabras clave. Las respuestas cerradas **no** pasan por palabras clave: hoy "Gerencia o dirección" activa `estrategia` por "dirección"; ya no ocurre. `validar()` en `puntuacion.py` devuelve errores por pregunta (opción inexistente, más de `max`, texto largo, escala fuera de 1–5) para que T08 responda 422.

**Efecto en `empresa_ficticia_01`:** con el objetivo cerrado "Reducir costos operativos" (→ procesos, tecnologia), las rutas relevantes son procesos, tecnologia, cliente y datos; `ia_gobierno` (92) queda 5.ª, no entre las 4 primeras como en la v2 (§1). Índice y 7 rutas críticas no cambian. Pruebas de ALIX que dependen de 14 preguntas o 7 dimensiones se actualizan en la misma tarea.

## 5. Motor del diagnóstico (`app/diagnostico/`, puro y determinístico)

```python
def diagnosticar(respuestas: dict, fuentes: Fuentes | None = None) -> Diagnostico:
    # 1. validar(respuestas)            -> ErrorValidacion(campo, motivo)   (escala 1-5, opciones existentes, 0-3 dolores, 280 car.)
    # 2. base = desde_respuestas(...)   -> puntuación 1-5, rutas, recomendación de plan  (código existente)
    # 3. indice_100, nivel, nombre_nivel
    # 4. fortalezas = 2 dimensiones con mayor puntaje; brechas = todas con (puntaje, nivel actual)
    # 5. bloqueantes = rutas[:3] con texto de metodologia/catalogo/informe.yaml
    # 6. casos = seleccionar_casos(sector, dolores, rutas, nivel_global, catalogo)  -> 3..5
    # 7. matriz = priorizar(casos)      (rubricas/priorizacion.yaml)
    # 8. valor por caso (REQ-5.2) con supuestos por tamaño
    # 9. lead_score (interno)
    # 10. versiones = {encuesta, rubrica, rutas, catalogo, lead_score: version + sha256[:12], motor: "1.0.0"}
```

**Hecho (2026-12-01, T03):** `diagnosticar` (pasos 1–5 y 10) en `app/diagnostico/motor.py`. Fortalezas y brechas desempatan por el orden de la rúbrica (validar con JHERZ; alternativa: por peso). La huella de cada fuente se calcula con `

` → `
` para que Windows (`core.autocrlf`) y el contenedor Linux registren la misma versión. La recomendación de plan no se expone al prospecto.

Selección de casos (`casos_uso.py`):
1. Candidatos: `sector` del caso ∈ {sector elegido, "transversal"}; `nivel_min ≤ nivel_global ≤ nivel_max`.
2. Afinidad = 3 × (dolores del usuario que mapean a rutas del caso) + {critica: 3, alta: 2, media: 1, baja: 0} de la mejor ruta del caso.
3. Orden: afinidad desc, esfuerzo asc, valor desc, id asc. Se toman 5; si hay menos de 3 se completa con transversales de habilitación.

**Hecho (2026-12-01, T04):** afinidad = `puntos_por_dolor` × (dolores elegidos ∩ `dolores` del caso) + puntos de la ruta más crítica del caso; los puntos, mínimo/máximo y el margen ±30 % están en `casos_uso.yaml → seleccion`. El relleno (< 3) toma transversales de habilitación sin mirar el nivel. Cada caso sale con `impacto`, `esfuerzo`, `cuadrante` y `puntaje_priorizacion` (`priorizar` de ALIX) y `valor_estimado`.

Valor (`valor.py`): `horas_ahorradas_mes = horas_tarea_mes[tamano] × porcentaje_ahorro`; `valor_mes = horas × costo_hora[tamano]` (COP, del catálogo). Devuelve fórmula, supuestos y rango ±30 % como "orientativo".

Lead score (`politicas/lead_score.yaml`, 0–100): tamaño 30, rol 25, plazo 25, madurez 20 (los niveles 2–3 puntúan más: hay brecha y capacidad de ejecutar). Valores por opción en el YAML.

**Hecho (2026-12-01, T05):** `lead_score.calcular(contexto, nivel)` = Σ peso × valor (0–1) de la opción, redondeo hacia arriba en .5; `validar_politica` exige pesos que suman 100 y un valor por opción. Se separa del paso 9 de `diagnosticar`: el resultado del motor es lo que ve el prospecto y no debe llevarlo (lo garantiza una prueba).

## 6. API

Contrato (`/publico` sin autenticación, con límites; `/admin` con sesión):

| Método y ruta | REQ | Notas |
|---|---|---|
| `GET /publico/encuesta` | 2.8 | Encuesta v2 sin campos internos; `Cache-Control: max-age=300` |
| `POST /publico/diagnosticos` | 3.x, 4.1, 5.5, 5.6, 7.1 | Cuerpo: `respuestas`, `registro`, `consentimiento {acepta_tratamiento, acepta_contenido, version_politica}`, `turnstile_token`, `campo_trampa`, header `Idempotency-Key` (uuid generado al iniciar). Respuesta 201: `{diagnostico_id, indice, nivel, nombre_nivel, dimensiones[], rutas_criticas[3], url_agenda}`. 409 si la clave ya existe → devuelve el mismo resultado |
| `POST /publico/eventos` | 9.1 | `{tipo, sesion, seccion?}`; lista blanca de tipos; sin IP guardada; 204 |
| `POST /publico/derechos` | 8.1 | `{correo, tipo: consulta|actualizacion|supresion, detalle}`; acuse por correo |
| `POST /publico/agenda/webhook` | 6.2 | Firma HMAC del proveedor; asocia por `metadata.diagnostico_id` |
| `POST /admin/login`, `POST /admin/logout` | 7.4 | Contraseña con hash argon2 en variable de entorno; cookie `HttpOnly; Secure; SameSite=Strict`; 5 intentos/15 min |
| `GET /admin/diagnosticos?sector&nivel&score_min&estado` | 7.3 | Paginado |
| `GET /admin/diagnosticos/{id}` · `GET /admin/diagnosticos/{id}/informe.pdf` | 6.2, 5.7 | PDF regenerado |
| `POST /admin/diagnosticos/{id}/convertir` | 10.x | Crea organización ALIX y copia respuestas |
| `POST /admin/derechos/{id}/resolver` | 8.2 | Supresión con anonimización |

`ALIX_HABILITAR_CONSOLA=false` en producción: el router de consola no se monta (C8).

**Hecho (2026-12-01, T06):** la variable vale `false` por defecto (falla cerrada: si se olvida en producción, la consola no se expone). `/salud` queda siempre; `GET /encuesta` y `/planes` son de la consola. El público tendrá su propia `GET /publico/encuesta` sin campos internos (T08).

## 7. Datos (migración `001_diagnostico_publico.sql`)

```sql
CREATE TABLE prospectos (id uuid PK, correo citext UNIQUE NOT NULL, nombre text, organizacion text, cargo text,
  ciudad text, telefono text, creado timestamptz, suprimido timestamptz);
CREATE TABLE autorizaciones (id uuid PK, prospecto_id uuid FK, finalidad text, version_politica text,
  texto_mostrado text, aceptada boolean, fecha timestamptz);           -- REQ-3.4, una fila por finalidad
CREATE TABLE diagnosticos (id uuid PK, prospecto_id uuid FK NULL, clave_idempotencia uuid UNIQUE,
  respuestas jsonb, resultado jsonb, indice int, nivel int, sector text, lead_score int,
  versiones jsonb, estado_informe text, estado_agenda text, organizacion_id uuid NULL FK, convertido_por text,
  creado timestamptz);
CREATE TABLE trabajos (id bigserial PK, tipo text, payload jsonb, estado text, intentos int, proximo_intento timestamptz,
  ultimo_error text, creado timestamptz);                              -- outbox: enviar_informe, notificar_admin, recordatorio
CREATE TABLE citas (id uuid PK, diagnostico_id uuid FK, proveedor_ref text UNIQUE, inicio timestamptz, estado text);
CREATE TABLE eventos_embudo (id bigserial PK, tipo text, sesion uuid, seccion text, creado timestamptz);  -- sin PII
CREATE TABLE solicitudes_titular (id uuid PK, correo citext, tipo text, detalle text, estado text, creado timestamptz,
  resuelto timestamptz, resuelto_por text);
CREATE TABLE migraciones (version text PK, aplicada timestamptz);
```

`migrar.py` aplica en orden los `.sql` no registrados en `migraciones`. `esquema.sql` sigue siendo la base inicial de ALIX.

**Hecho (2026-12-01, T07):** `esquema.sql` se registra como `000_esquema` (se aplica solo si la base está vacía, p. ej. Supabase en T21); candado `pg_advisory_xact_lock`. `RepositorioPublico.registrar_diagnostico` escribe prospecto (upsert por correo, `citext`), autorizaciones, diagnóstico y trabajos (`enviar_informe`, `notificar_admin`, payload solo con `diagnostico_id`) en una transacción, idempotente por `clave_idempotencia`. Se agregaron `NOT NULL`, `CHECK` de estados y rangos, e índices para los filtros de `/admin`. Riesgo: `migraciones` no guarda huella del archivo; si una versión registrada no coincide con el `.sql` (pasó en la BD local), no se detecta.

## 8. Flujos críticos

**Hecho (2026-12-01, T08), con ajustes al orden:** campo trampa (400 sin guardar) → clave de idempotencia ya usada (409 con el mismo cuerpo, sin volver a pedir Turnstile: el token es de un solo uso) → validación de registro, consentimiento y respuestas (422 con todos los errores en `detail.errores`, claves `registro.*`, `consentimiento.*`, `respuestas.*`) → Turnstile (403, falla cerrada) → límite por IP (429 + `Retry-After`) → registro. Validar primero evita que un error de digitación gaste el token o el cupo. El texto de autorización que se guarda como evidencia sale de `politicas/consentimiento.yaml` según `version_politica` (nuevo `GET /publico/consentimiento`), nunca del navegador. `url_agenda` lleva solo `metadata[diagnostico_id]`; nombre y correo los agrega la landing.

Registro (una transacción): validar Turnstile y campo trampa → límite por IP → `diagnosticar` → upsert prospecto → insertar autorizaciones → insertar diagnóstico (`estado_informe = pendiente`) → encolar `enviar_informe` y `notificar_admin` → responder. El correo nunca se envía dentro de la petición.

Worker (hilo en el mismo contenedor, cada 20 s, `SELECT … FOR UPDATE SKIP LOCKED`): `enviar_informe` arma contexto → HTML → PDF → Resend. Fallo ⇒ `intentos += 1`, `proximo_intento = now() + 1, 5, 15 min`; al cuarto fallo ⇒ `estado_informe = no_entregado` + `notificar_admin`. Una vez al día encola `recordatorio` para diagnósticos con `estado_agenda = sin_agendar`, más de 3 días, autorización comercial y sin recordatorio previo.

**Informe (T09, 2026-12-01):** `app/informe/generar.py` (Jinja2 con autoescape → WeasyPrint con un `URLFetcher` que bloquea archivos y red), `graficos.py` (radar y matriz en SVG), plantilla `informe.html.j2` con secciones `data-seccion="a"…"i"`. Se regenera desde el `resultado` guardado (REQ-5.7). Valor 0 se muestra como "Valor no monetario". `Dockerfile` multi-etapa (`pruebas`, `produccion`), usuario sin privilegios.

**Outbox (T10, 2026-12-01):** un trabajo por transacción (`siguiente_trabajo`, `FOR UPDATE SKIP LOCKED`) que se mantiene abierta durante el envío: si el proceso muere, el trabajo vuelve a quedar disponible sin estado intermedio (no hace falta `reservado_hasta`). `ultimo_error` guarda solo tipo y código HTTP. El hilo arranca con `ALIX_WORKER_ACTIVO=true` (lifespan de FastAPI). Titular suprimido ⇒ no se envía el informe. Cada correo al prospecto lleva el canal de derechos (REQ-8.1).

**Agenda (T11, 2026-12-01):** `POST /publico/agenda/webhook` valida HMAC-SHA256 del cuerpo crudo (`X-Cal-Signature-256`, falla cerrada sin `CAL_WEBHOOK_SECRET`), asocia por `payload.metadata.diagnostico_id` y guarda solo `uid`, inicio y estado (nada de los asistentes); responde 200 si no puede asociar para que Cal.com no reintente. Recordatorio: `ProgramadorDiario` (una vez al día desde `ALIX_HORA_RECORDATORIO_UTC`) → `encolar_recordatorios(ahora, 3, finalidad)` con la finalidad de `politicas/consentimiento.yaml → finalidad_contacto_comercial`; el índice único de `002_recordatorio_unico.sql` lo hace único. Al enviarlo se revisa otra vez agenda y supresión.

## 9. Frontend (`frontend/landing`)

- Astro estático; la isla React solo hidrata en `/diagnostico` (LCP de la home sin JavaScript de la isla).
- Identidad JHERZ.TECH (fondo oscuro, azul eléctrico, Montserrat + Michroma): tokens de `docs/calculadora-costos.html`.
- `Asistente.tsx`: máquina de estados `inicio → seccion[i] → registro → enviando → resultado | error`; estado en `localStorage` (`alix-diagnostico-v2`) con la versión de la encuesta (si cambia, se descarta).
- Radar en SVG propio (8 ejes), sin librería de gráficos.
- Validación de campos en cliente idéntica a la del servidor (correo, longitudes); el servidor es la autoridad.
- Eventos de embudo con `navigator.sendBeacon`.
- Agenda: botón que abre Cal.com con `name`, `email` y `metadata[diagnostico_id]` prellenados.

## 10. Estrategia de pruebas

| Nivel | Herramienta | Qué cubre |
|---|---|---|
| Motor | pytest (sin BD) | Casos de referencia: todo 1 (índice 0), todo 5 (100), mixto, sector "Otro", `empresa_ficticia_01`; determinismo (2 corridas iguales); desempates; validación |
| API | pytest + `TestClient`, repositorio en memoria inyectado con `Depends` | 201/409/422, consentimiento obligatorio, idempotencia, campo trampa, Turnstile simulado, consola apagada |
| Integración BD | pytest `-m db` con `docker compose up -d db` | migración, transacción del registro, `SKIP LOCKED`, supresión |
| Outbox | pytest con proveedor de correo falso | 3 reintentos, `no_entregado`, notificación |
| Informe | pytest | el HTML contiene las 9 secciones; el PDF se genera y tiene > 0 páginas |
| Frontend | Vitest | máquina de estados, persistencia, validación |
| E2E | Playwright (360 px y 1366 px) | flujo completo contra la API local con correo falso |
| Rendimiento | Lighthouse móvil | LCP < 2,5 s en `/` y `/diagnostico` |

## 11. Seguridad y Ley 1581

- Datos personales solo en `prospectos`, `autorizaciones` y `solicitudes_titular`. Los logs registran `diagnostico_id`, nunca correo ni nombre (filtro de logging probado).
- Secretos solo en variables de entorno: `RESEND_API_KEY`, `TURNSTILE_SECRET`, `CAL_WEBHOOK_SECRET`, `ADMIN_CORREO`, `ADMIN_USUARIO`, `ADMIN_HASH` (la sesión de `/admin` va en memoria, T13: no hace falta `SESION_SECRETO`), `DATABASE_URL`.
- CORS solo para `https://jherz.tech` (y el dominio de preview en desarrollo).
- Cifrado en reposo y TLS: lo da Supabase; verificar en su panel y documentarlo.
- Transferencia internacional: si la BD o el proveedor de correo están fuera de Colombia, la política debe declararlo. [VERIFICAR con quien redacte la política, D8]

## 12. Hallazgos del código existente que afectan este plan

| Severidad | Ubicación | Hallazgo | Tratamiento |
|---|---|---|---|
| Crítico (si se expone) | `app/main.py` | Ninguna ruta tiene autenticación; `/conversar` gasta tokens de cualquier organización conocida | T07: apagar consola en prod |
| Alto | `app/agente/alix.py` + `repositorio.historial(limite=40)` | El corte por número de mensajes puede dejar un `tool_result` sin su `tool_use`; la API de Mensajes rechaza ese historial | Fuera de esta feature; registrar en hoja de ruta (feature 002) |
| Medio | `rag/recuperador.py` | Índice HNSW + filtro `organizacion_id` puede devolver menos de `k` resultados | Feature 002; evaluar `hnsw.iterative_scan` de pgvector |
| ~~Medio~~ | `encuesta/puntuacion.py` | `faltantes` exige todas las preguntas, incluidas las de texto | Resuelto en T02 |
| ~~Medio~~ | `rutas/criticidad.py` | Las palabras clave se buscan en todas las respuestas `ctx_*`, incluidas las cerradas (rol, sector) | Resuelto en T02 |
| Bajo | `main.py` `RespuestasEncuesta` + `repositorio.guardar_respuestas` | La consola no acepta listas (`ctx_dolores`) y guarda `str(valor)`, así que una lista volvería como texto y no activaría rutas | T08 (API pública con su propio almacenamiento) y feature 002 (consola) |

## 13. Riesgos

| Riesgo | Mitigación |
|---|---|
| Base de datos gratuita pausada ⇒ leads perdidos | Plan pago o monitor de salud (ADR-004) |
| Correo en spam | SPF, DKIM y DMARC en el DNS de Google de `jherz.tech` antes del lanzamiento |
| Reemplazar la landing actual rompe el sitio público | La nueva landing se publica primero como preview de Render; el cambio del dominio se hace al final con aprobación |
| Catálogo de casos pobre ⇒ informe genérico | Borrador incluido; JHERZ lo valida antes de T04 |
| WeasyPrint en Windows | Correr en Docker; en Windows las pruebas de PDF se marcan `-m pdf` |
| Política de datos sin aprobar | Bloquea el paso a producción (D8), no el desarrollo |
