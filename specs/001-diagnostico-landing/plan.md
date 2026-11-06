# Plan 001 — Diagnóstico de ALIX en la landing de JHERZ.TECH

Spec: `spec.md` v0.5 · Estado: borrador · Decisiones: ADR-003 (diagnóstico público) y ADR-004 (despliegue y servicios).

## 1. Hechos de partida (verificados el 2026-11-03)

- El backend de ALIX existe (FastAPI, Postgres + pgvector). Línea base de T00 (2026-11-03): **52 pruebas en verde** con Python 3.14.3 y extra `dev` en `backend/.venv`. T01a había anotado el mismo número con Python 3.13.
- El motor que necesita la landing ya es **puro** (sin BD): `puntuar`, `calcular_rutas`, `recomendar_plan` y `desde_respuestas` en `app/rutas/criticidad.py`; `priorizar` en `app/portafolio/priorizacion.py`.
  Con el caso `empresa_ficticia_01` (con `ia_1..3` = 1, 1, 2) da índice 1,85 (21/100), 7 rutas críticas e `ia_gobierno` entre las 4 primeras; plan recomendado Profesional. Falta corregir en T02 la relevancia y el campo `completa`, que hoy siempre da falso desde `desde_respuestas`.
- La landing actual de `jherz.tech` corre en **Render** y es una página estática "en construcción" (correo, WhatsApp y el método J-H-E-R-Z); DNS del dominio en Google. Su código no está en esta carpeta. El repositorio git se creó el 2026-11-03. En Supabase hay 3 proyectos pausados ajenos a ALIX.
- Las rutas `/organizaciones/...` no tienen autenticación.

## 2. Arquitectura

Monolito modular: un backend FastAPI con tres routers y una landing estática.

```
 jherz.tech (Render Static Site, Astro)                  api.jherz.tech (Render Web Service, Docker)
 ┌───────────────────────────────────┐   HTTPS/CORS     ┌──────────────────────────────────────────────┐
 │ /            landing (REQ-1)      │ ───────────────► │ /publico/*  encuesta, diagnosticos, eventos, │
 │ /diagnostico isla React (REQ-2..4)│                  │             derechos, webhooks, enlaces, salud│
 │ /politica-datos                   │                  │ /admin/*    login, leads, convertir (REQ-7,10)│
 └───────────────────────────────────┘                  │ /organizaciones/*  consola ALIX (APAGADA en   │
        │ Turnstile (anti-bot)                          │             prod hasta feature 002)           │
        │ Cal.com enlace (agenda)                       │                                              │
                                                        │ app/diagnostico  motor puro (sin BD)         │
                                                        │ app/informe      Jinja2 → HTML → PDF          │
                                                        │ app/notificaciones outbox + Resend            │
                                                        └───────────────┬──────────────────────────────┘
                                                                        │ Postgres 16 + pgvector (Render, virginia)
```

Atributos que mandan: privacidad (Ley 1581), conversión (LCP, ≤10 min), mantenibilidad del modelo (YAML), costo bajo.

## 3. Estructura de carpetas (nuevo en **negrita**)

```
alix/
├── **specs/**  constitution.md · 001-diagnostico-landing/{spec,plan,tasks}.md
├── encuesta/madurez_digital.yaml          # v3: opciones con id, sector/rol/plazo cerrados, dolores multi, IA (D1)
├── metodologia/
│   ├── rubricas/madurez.yaml              # + version, + dimensión ia_gobierno
│   ├── rutas.yaml                         # + ruta ia_gobierno
│   └── **catalogo/** casos_uso.yaml · informe.yaml (textos, 30-60-90, checklist)
├── politicas/ carga.yaml · **lead_score.yaml** · **autorizacion.yaml**
├── backend/app/
│   ├── main.py                            # solo arma la app e incluye routers
│   ├── **api/** consola.py (endpoints actuales) · publico.py · admin.py
│   ├── **diagnostico/** motor.py · casos_uso.py · valor.py · lead_score.py · versiones.py
│   ├── **informe/** contexto.py · render.py · plantillas/informe.html.j2 · radar.py
│   ├── **notificaciones/** correo.py · outbox.py · worker.py
│   ├── **seguridad/** turnstile.py · limite.py · sesion_admin.py · enlaces.py
│   └── db/ **migraciones/** 000_base.sql (antes esquema.sql) · 001_diagnostico_publico.sql · **migrar.py** · **repositorio_publico.py**
├── backend/tests/ **test_motor_diagnostico.py · test_api_publico.py · test_outbox.py · test_admin.py**
├── frontend/**landing/**  (Astro + isla React + TypeScript; Vitest; Playwright)
└── **Dockerfile** (backend, incluye librerías de WeasyPrint)
```

## 4. Cambios al método (datos, no código)

**Hecho (2026-11-03, D1):** encuesta `version: 2` con la sección "IA y gobierno de datos" (`ia_1..ia_3`), rúbrica `version: 2` con `ia_gobierno` y ruta `ia_gobierno` en `rutas.yaml` (palabras clave sin la cadena suelta "ia", porque la coincidencia es por subcadena). 5 pruebas nuevas.

**Pendiente:** T02 da soporte en código a `tipo: seleccion | multiple`, `obligatoria` (por defecto `true`) y `publica` (por defecto `true`). T01b lleva la encuesta a `version: 3` con el contexto cerrado. Cada opción es `{id, etiqueta, rutas}`, se guarda el `id` y catálogo y encuesta usan los mismos ids:

| id | Tipo | Cambio |
|---|---|---|
| ctx_sector | seleccion | `salud` Salud; `comercio_distribucion` Comercio y distribución; `manufactura` Manufactura; `servicios_profesionales` Servicios profesionales; `educacion` Educación; `financiero_seguros` Financiero y seguros; `sector_publico` Sector público; `agro` Agro; `tecnologia` Tecnología; `otro` Otro. Sin `rutas:` |
| ctx_tamano | seleccion | Rangos 1-20, 21-250, 251-1000 y Más de 1000 (C36); el `id` es el rango, que ya usan `carga.yaml` y `casos_uso.yaml`. Sin `rutas:` |
| ctx_rol | seleccion (nuevo) | `gerencia` Gerencia o dirección; `lider_area` Líder de área; `tecnologia` Tecnología; `operaciones` Operaciones; `otro` Otro. Sin `rutas:` |
| ctx_objetivo | seleccion (antes texto) | `reducir_costos` Reducir costos operativos → procesos; `crecer_ventas` Crecer en ventas → cliente, estrategia; `experiencia_cliente` Mejorar la experiencia del cliente → cliente; `decidir_datos` Decidir con datos → datos; `cumplimiento_riesgos` Cumplimiento y control de riesgos → ia_gobierno, procesos |
| ctx_dolores | multiple 0–3 (nuevo), `obligatoria: false`, `max_opciones: 3` | `atencion_cliente` Atención al cliente → cliente; `pedidos_ventas` Pedidos y ventas → procesos, cliente; `facturacion_cartera` Facturación y cartera → procesos; `reportes` Reportes e indicadores → datos; `documental` Gestión documental → procesos; `inventario_compras` Inventario y compras → datos, procesos; `talento_nomina` Talento humano y nómina → talento, procesos; `agendamiento` Agendamiento y citas → cliente, procesos |
| ctx_dolor | texto, `obligatoria: false`, `publica: false`, `max_caracteres: 280` | solo en la consola de ALIX (palabras clave) |
| ctx_plazo | seleccion (nuevo) | `0_3` 0–3 meses; `3_6` 3–6 meses; `6_12` 6–12 meses; `sin_definir` Sin definir. Sin `rutas:` |
| ia_1..ia_3 | escala, `ia_gobierno` | ya agregadas (v2) |

Total tras T01b: 7 de contexto + 17 de escala = 24 en la encuesta; **23 públicas**, sin `ctx_dolor` (REQ-2.2).

**Relevancia por mapeo (REQ-2.10):** `calcular_rutas` marca `relevante` si una opción elegida en `ctx_objetivo`/`ctx_dolores` declara la ruta **o** si `ctx_dolor` contiene sus palabras clave. Sector, tamaño, rol y plazo no influyen; hoy el código une todo `ctx_*` y por eso "Manufactura" activa `procesos`. Las palabras clave siguen coincidiendo por subcadena solo en el texto libre.

**Respuestas múltiples:** se guardan como JSON en `respuestas_encuesta.valor` y se leen de vuelta como lista; `RespuestasEncuesta` acepta listas. Prueba de ida y vuelta en T02. Las pruebas de ALIX que dependen de la forma de la encuesta se actualizan en la tarea que las afecta.

## 5. Motor del diagnóstico (`app/diagnostico/`, puro y determinístico)

```python
def diagnosticar(respuestas: dict) -> Diagnostico:
    # 1. validar(respuestas)            -> ErrorValidacion(campo, motivo)   (escala 1-5, opciones existentes, 0-3 dolores, 280 car.)
    # 2. base = desde_respuestas(...)   -> puntuación 1-5, rutas, recomendación de plan  (código existente)
    # 3. indice_100 = (round(g * 100) - 100) // 4, equivalente exacto de floor((g-1)/4*100); nivel = int(g); nombre_nivel
    # 4. fortalezas = 2 dimensiones con mayor puntaje; brechas = todas con (puntaje, nivel actual)
    # 5. bloqueantes = rutas de nivel >= media, hasta 3, con texto de informe.yaml; si no hay: "sin bloqueantes significativos"
    # 6. casos = seleccionar_casos(sector, dolores, rutas, nivel_global, catalogo)  -> 3..5
    # 7. matriz = priorizar(casos)      (rubricas/priorizacion.yaml)
    # 8. valor por caso (REQ-5.2) con supuestos por tamaño
    # 9. lead_score(respuestas, correo_verificado=False) (interno): puntaje inicial, con verificado = 0
    # 10. versiones = {encuesta, madurez, priorizacion, rutas, carga, casos_uso, informe, lead_score: version + sha256[:12], motor: "1.0.0"}
```

Selección de casos (`casos_uso.py`), con pesos, desempate y rango en el bloque `seleccion:` de `casos_uso.yaml`:
1. Candidatos: `sectores` del caso contiene el sector elegido o "transversal"; `nivel_min ≤ nivel_global ≤ nivel_max`.
2. Afinidad = `peso_dolor` (3) × (dolores del usuario presentes en `dolores` del caso) + `peso_criticidad` {critica: 3, alta: 2, media: 1, baja: 0} de la mejor ruta del caso.
3. Orden: afinidad desc y luego `desempate` (esfuerzo asc, valor desc, id asc). Se toman 5. El validador del catálogo exige al menos 3 candidatos por sector y nivel; así no hace falta completar con casos fuera de rango, y todo-5 no recibe habilitación.

Valor (`valor.py`): `horas_ahorradas_mes = horas_tarea_mes[tamano] × porcentaje_ahorro`; `valor_mes = horas × costo_hora[tamano]` (COP, del catálogo). Devuelve fórmula, supuestos y el rango de `seleccion:` (±30 %) como "orientativo". Si `valor_mes` es 0 (hoy `politica_uso_ia`), el informe (T09/T10) muestra "reduce riesgo, sin ahorro directo" en lugar de $0.

`seleccion:` trae además `maximo` y `minimo_candidatos`, y el catálogo suma `tipos` y `validacion` (quién validó y cuándo; hecho en T04). `Diagnostico` expone `casos_uso`, `matriz` y `valor_estimado`.

Lead score (`politicas/lead_score.yaml`, 0–100; D7, ajustable): tamaño 25, rol 25, plazo 25, madurez 15 (los niveles 2–3 puntúan más: hay brecha y capacidad de ejecutar), `correo_verificado` 10. Valores por opción en el YAML. Al registrar se guarda `lead_score_inicial` con verificado = 0 y, junto al diagnóstico, el peso de `correo_verificado` de esa versión. `lead_score` es el actual: al verificar vale inicial + ese peso guardado, de modo que un cambio posterior del YAML no altera el resultado. Si el prospecto ya estaba verificado, un diagnóstico nuevo nace con el peso sumado en `lead_score`; el inicial sigue sin él. La notificación lleva el inicial y `/admin` muestra y filtra por el actual.

## 6. API

Contrato (`/publico` sin autenticación, con límites; `/admin` con sesión):

| Método y ruta | REQ | Notas |
|---|---|---|
| `GET /publico/salud` | C21 | `{ok: true}`, sin más datos; health check de Render |
| `GET /publico/encuesta` | 2.8, 2.9 | Encuesta v3 sin preguntas `publica: false` ni campos internos (`rutas:`); `Cache-Control: max-age=300` |
| `GET /publico/autorizacion` | 3.2, 3.4 | Versión vigente y textos de las dos finalidades, desde `politicas/autorizacion.yaml` |
| `POST /publico/diagnosticos` | 3.x, 4.1, 5.5, 5.6, 7.1 | Cuerpo: `respuestas`, `registro`, `consentimiento {acepta_informe_contacto, acepta_contenido, version_autorizacion}`, `turnstile_token`, `campo_trampa`, header `Idempotency-Key` (uuid generado al iniciar). Respuesta 201: `{diagnostico_id, indice, nivel, nombre_nivel, dimensiones[], bloqueantes[0..3], mensaje_bloqueantes, url_agenda}`. Clave existente con el mismo hash del cuerpo (sin `turnstile_token`) → 409 con el mismo resultado; con otro hash → 422. Versión de autorización desconocida o pregunta no pública → 422. Más de 3 por correo en 24 h → 429 |
| `POST /publico/eventos` | 9.1 | `{tipo, sesion, seccion?}`; lista blanca: `visita`, `inicio`, `abandono_seccion` (exige `seccion`, de la lista de títulos de la encuesta o `registro`) y `clic_agendar`; sin IP guardada; 204. `registro_completado`, `informe_entregado` y `sesion_agendada` los escribe el servidor |
| `POST /publico/derechos` | 8.1 | `{correo, tipo: consulta/actualizacion/supresion, detalle}`; misma respuesta exista o no el correo; envía enlace firmado de confirmación |
| `GET` · `POST /publico/derechos/confirmar/{token}` | 8.1, 5.10 | GET muestra la página. POST confirma: solo una solicitud confirmada llega al administrador; no toca `correo_verificado` ni el lead score |
| `GET` · `POST /publico/derechos/eliminar/{token}` | 5.8, 5.9, 5.10, 8.1 | "No lo solicité / eliminar mis datos". GET muestra la página. POST crea la solicitud de supresión ya confirmada y marca `envios_detenidos`; no toca `correo_verificado` ni el lead score |
| `GET` · `POST /publico/agendar/{token}` | 5.8, 5.10, 6.1 | GET muestra la página. POST ("Confirmar y agendar") marca `correo_verificado`, actualiza `lead_score` (§5) y redirige a Cal.com |
| `GET` · `POST /publico/envios/detener/{token}` | 5.9, 5.10, 6.4 | GET muestra la página. POST marca `envios_detenidos`; no verifica el correo |
| `GET` · `POST /publico/contenido/confirmar/{token}` | 3.5, 5.10 | GET muestra la página. POST ("Confirmar suscripción") es el segundo paso del doble opt-in: marca `contenido_confirmado` y `correo_verificado`, y actualiza `lead_score` (§5) |
| `POST /publico/correo/webhook` | 5.4 | Rebote del proveedor, con firma [VERIFICAR en Resend]; marca `no_entregado` y notifica |
| `POST /publico/agenda/webhook` | 6.2 | Firma HMAC del proveedor; asocia por `metadata.diagnostico_id` |
| `POST /admin/login`, `POST /admin/logout` | 7.4 | Contraseña con hash argon2 en variable de entorno; cookie `HttpOnly; Secure; SameSite=Strict`; 5 intentos/15 min |
| `GET /admin/diagnosticos?sector&nivel&score_min&estado` | 7.3 | Paginado |
| `GET /admin/diagnosticos/{id}` · `GET /admin/diagnosticos/{id}/informe.pdf` | 6.2, 5.7, 10.1 | El detalle incluye la recomendación de plan; PDF regenerado |
| `POST /admin/diagnosticos/{id}/convertir` | 10.x | Crea organización ALIX y copia respuestas |
| `GET /admin/derechos` · `GET /admin/derechos/ver` | 8.1 | Solo solicitudes confirmadas; JSON y vista |
| `POST /admin/derechos/{id}/resolver` | 8.2 | Supresión con anonimización. Una organización convertida sin plan se borra; con plan se conserva y se avisa (provisional, [VALIDAR LEGAL D8]) |

`ALIX_HABILITAR_CONSOLA=false` en producción: no se montan el router de consola, `/salud`, `/planes` ni `/encuesta`, y FastAPI se crea sin `/docs` ni `/openapi.json` (C8, C21). Si la variable no está definida, se comporta como `false`.

## 7. Datos (migración `001_diagnostico_publico.sql`)

```sql
CREATE TABLE prospectos (id uuid PK, correo citext UNIQUE NOT NULL, correo_verificado timestamptz,   -- se inserta si no existe; nunca se sobrescribe
  contenido_confirmado timestamptz, envios_detenidos timestamptz, creado timestamptz);  -- la supresión borra la fila
CREATE TABLE autorizaciones (id uuid PK, prospecto_id uuid FK ON DELETE CASCADE, finalidad text, version_autorizacion text,
  texto_mostrado text, aceptada boolean, fecha timestamptz);           -- REQ-3.4, una fila por finalidad
CREATE TABLE diagnosticos (id uuid PK, prospecto_id uuid FK NULL ON DELETE SET NULL, clave_idempotencia uuid UNIQUE, hash_cuerpo text,
  respuestas jsonb, resultado jsonb, indice int, nivel int, sector text, lead_score_inicial int, lead_score int, peso_correo_verificado int,
  versiones jsonb, estado_informe text, estado_agenda text, organizacion_id uuid NULL FK, convertido_por text,
  creado timestamptz);
CREATE TABLE registros_diagnostico (diagnostico_id uuid PK FK ON DELETE CASCADE, nombre text, organizacion text, cargo text,
  ciudad text, telefono text, creado timestamptz);                     -- REQ-3.9: snapshot por diagnóstico
CREATE TABLE trabajos (id bigserial PK, tipo text, payload jsonb, estado text, intentos int, proximo_intento timestamptz,
  reservado_hasta timestamptz, enviado timestamptz, proveedor_ref text,  -- payload solo con ids, sin datos personales
  ultimo_error text, creado timestamptz);                              -- outbox: enviar_informe, notificar_admin, recordatorio
CREATE TABLE citas (id uuid PK, diagnostico_id uuid FK, proveedor_ref text UNIQUE, inicio timestamptz, estado text);
CREATE TABLE eventos_embudo (id bigserial PK, tipo text, sesion uuid, seccion text, creado timestamptz);  -- sin PII
CREATE TABLE solicitudes_titular (id uuid PK, correo citext NULL, correo_hash text, tipo text, detalle text NULL, estado text,
  confirmada timestamptz, creado timestamptz,                          -- al atender una supresión: correo y detalle = NULL
  resuelto timestamptz, resuelto_por text);
```

`migrar.py` crea la tabla `migraciones (version text PK, aplicada timestamptz)` si no existe y aplica en orden los `.sql` no registrados. `000_base.sql` reemplaza a `esquema.sql` como base de ALIX y crea las extensiones `vector`, `pgcrypto` y `citext`. `docker-compose.yml` deja de montar `esquema.sql`, de modo que Docker y Render se crean igual. En Render se usa la conexión interna con `PGSSLMODE=require` y `migrar` corre como comando de pre-deploy (T07b).

Enlaces firmados (`seguridad/enlaces.py`): HMAC con `ENLACES_SECRETO` sobre propósito, id y expiración. El GET solo muestra la página; el cambio de estado va en un POST desde un botón explícito y repetirlo no tiene efecto adicional. Al marcar `correo_verificado`, se actualiza el `lead_score` de los diagnósticos de ese prospecto (§5). La expiración se configura por propósito: [SUPUESTO] 30 días los botones de los correos, 7 días la confirmación de una solicitud hecha en `POST /publico/derechos`. El límite de diagnósticos por correo se configura en `config.py` (3 cada 24 h).

## 8. Flujos críticos

Registro. Antes de la transacción: límite por IP (posición `ALIX_IP_SALTOS_PROXY` de `X-Forwarded-For` desde la derecha, se confirma en T21) → `Idempotency-Key` + hash del cuerpo (mismo hash: resultado guardado; otro: 422) → validación de datos y respuestas → campo trampa → Turnstile → `diagnosticar`. Turnstile va después de la clave porque su token es de un solo uso y un reintento legítimo fallaría, y después de la validación para que corregir un dato no lo gaste. En una transacción: insertar prospecto si no existe y bloquear su fila → comprobar 3 por correo en 24 h → insertar autorizaciones con el texto resuelto en el servidor → insertar diagnóstico (`estado_informe = pendiente`) y su snapshot → encolar `enviar_informe` y `notificar_admin` → responder. El correo nunca se envía dentro de la petición.

Worker (hilo en el mismo contenedor, un solo proceso, cada 20 s). Una transacción corta con `SELECT … FOR UPDATE SKIP LOCKED` reserva el trabajo 10 min (`reservado_hasta`). Fuera de la transacción, `enviar_informe` arma contexto → HTML → PDF → Resend, con clave de idempotencia = id del trabajo [VERIFICAR en Resend]. Otra transacción corta guarda `enviado` y `proveedor_ref`; el p95 del informe es `enviado − creado`. Una reserva vencida se puede retomar sin duplicar el correo gracias a la clave. Fallo ⇒ `intentos += 1`, `proximo_intento = now() + 1, 5, 15 min`; al cuarto fallo ⇒ `estado_informe = no_entregado` + `notificar_admin`. El webhook de rebote produce el mismo estado y aviso. Una vez al día encola `recordatorio` para diagnósticos con `estado_agenda = sin_agendar`, más de 3 días, sin `envios_detenidos` y sin recordatorio previo; no exige correo verificado (finalidad 1). El contenido y las ofertas (finalidad 2) exigen `correo_verificado`, `contenido_confirmado` y que no haya `envios_detenidos`. Cada correo lleva el aviso "si no lo solicitaste" y el botón "No lo solicité / eliminar mis datos". El del informe adjunta el PDF y lleva "Agendar" y, solo si eligió la finalidad 2, "Confirmar suscripción". El recordatorio y los de la finalidad 2 llevan además el enlace para detener los envíos.

Supresión (`POST /admin/derechos/{id}/resolver`), en una transacción: borrar snapshots de los diagnósticos del titular → `hash_cuerpo = NULL` → borrar prospecto (borra autorizaciones en cascada; `prospecto_id` queda NULL) → en la solicitud atendida, `correo` y `detalle` = NULL, conservando `correo_hash` (HMAC con `CORREO_HASH_SECRETO`, porque un hash simple de un correo se puede adivinar) y la fecha. [VALIDAR LEGAL D8]

## 9. Frontend (`frontend/landing`)

- Astro estático; la isla React solo hidrata en `/diagnostico` (LCP de la home sin JavaScript de la isla).
- Identidad JHERZ.TECH (fondo oscuro, azul eléctrico, Montserrat + Michroma): tokens de `docs/calculadora-costos.html`.
- `Asistente.tsx`: máquina de estados `inicio → seccion[i] → registro → enviando → resultado | error`; estado en `localStorage` (`alix-diagnostico-v3`) con la versión de la encuesta (si cambia, se descarta).
- Radar en SVG propio (8 ejes), sin librería de gráficos.
- Validación de campos en cliente idéntica a la del servidor (correo, longitudes); el servidor es la autoridad.
- Eventos de embudo con `navigator.sendBeacon` y un `Blob` de tipo `text/plain`: con JSON, el envío entre orígenes pide un preflight con credenciales que la API no permite.
- Agenda: botón de la pantalla de resultado que abre Cal.com solo con `metadata[diagnostico_id]`; nombre y correo los escribe la persona allá, para que no queden en la URL (decisión de Jacob, T20). No verifica el correo. El botón del correo pasa por `/publico/agendar/{token}`.

## 10. Estrategia de pruebas

| Nivel | Herramienta | Qué cubre |
|---|---|---|
| Motor | pytest (sin BD) | Casos de referencia: todo 1 (índice 0), todo 5 (100), mixto, borde 2,98 (49 / nivel 2), sector "Otro", `empresa_ficticia_01`; determinismo (2 corridas iguales); desempates; validación; relevancia por opción |
| API | pytest + `TestClient`, repositorio en memoria inyectado con `Depends` | 201/409/422/429, consentimiento obligatorio, idempotencia antes de Turnstile, campo trampa, Turnstile simulado con token de un solo uso, `X-Forwarded-For` falsificado, solo `/publico/*` y `/admin/*` montados, GET de enlaces firmados sin cambio de estado |
| Integración BD | pytest `-m db` (marcadores `db` y `pdf` registrados en `pyproject.toml`) con `docker compose up -d db` | migración desde BD vacía, transacción del registro, `SKIP LOCKED`, reserva vencida, supresión |
| Outbox | pytest con proveedor de correo falso | 3 reintentos, `no_entregado`, notificación, rebote, clave de idempotencia, `enviado` |
| Informe | pytest | el HTML contiene `data-seccion="a"…"i"`; el PDF se genera y tiene > 0 páginas |
| Frontend | Vitest | máquina de estados, persistencia, validación |
| E2E | Playwright (360 px y 1366 px) + `@axe-core/playwright` | flujo completo contra la API local con correo falso; sin violaciones serias de accesibilidad |
| Rendimiento | Lighthouse móvil en preview de Render, 3 corridas, mediana | LCP < 2,5 s en `/` (T15) y `/diagnostico` (T19); resultado < 3 s en staging (T21) |

## 11. Seguridad y Ley 1581

- Datos personales solo en `prospectos`, `autorizaciones`, `registros_diagnostico` y `solicitudes_titular`. `ctx_dolor` no entra por el flujo público. Los logs registran `diagnostico_id`, nunca correo, nombre ni el token de un enlace firmado (filtro de logging probado en T20).
- Secretos solo en variables de entorno: `RESEND_API_KEY`, `RESEND_WEBHOOK_SECRET`, `TURNSTILE_SECRET`, `CAL_WEBHOOK_SECRET`, `ADMIN_CORREO`, `ADMIN_HASH`, `SESION_SECRETO`, `ENLACES_SECRETO`, `CORREO_HASH_SECRETO`, `DATABASE_URL`.
- CORS solo para `https://www.jherz.tech` (la canónica), `https://jherz.tech` y el dominio de preview en desarrollo.
- Cifrado en reposo: lo da Render Postgres (AES-256, incluidos los respaldos). TLS: `PGSSLMODE=require` en la conexión interna, sin acceso externo.
- Transferencia internacional: si la BD o el proveedor de correo están fuera de Colombia, la política debe declararlo. [VERIFICAR con quien redacte la política, D8]

## 12. Hallazgos del código existente que afectan este plan

| Severidad | Ubicación | Hallazgo | Tratamiento |
|---|---|---|---|
| Crítico (si se expone) | `app/main.py` | Ninguna ruta tiene autenticación; `/conversar` gasta tokens de cualquier organización conocida | T06: en prod solo `/publico/*` y `/admin/*` |
| Alto | `app/agente/alix.py` + `repositorio.historial(limite=40)` | El corte por número de mensajes puede dejar un `tool_result` sin su `tool_use`; la API de Mensajes rechaza ese historial | Fuera de esta feature; registrar en hoja de ruta (feature 002) |
| Medio | `rag/recuperador.py` | Índice HNSW + filtro `organizacion_id` puede devolver menos de `k` resultados | Feature 002; evaluar `hnsw.iterative_scan` de pgvector |
| Medio | `encuesta/puntuacion.py` | `faltantes` exige todas las preguntas, incluidas las de texto | T02: soporte `obligatoria` |
| Medio | `rutas/criticidad.py` + `encuesta/puntuacion.py` | `completa` siempre falso desde `desde_respuestas`; relevancia sobre todo `ctx_*` | T02 |
| Medio | `main.py` + `db/repositorio.py` | Una respuesta múltiple se rechaza o se guarda como texto | T02: JSON de ida y vuelta |

## 13. Riesgos

| Riesgo | Mitigación |
|---|---|
| Base de datos gratuita pausada ⇒ leads perdidos | Plan pago o monitor de salud (ADR-004) |
| Correo en spam | SPF, DKIM y DMARC en el DNS de Google de `jherz.tech` antes del lanzamiento |
| Reemplazar la landing actual rompe el sitio público | La nueva landing se publica primero como preview de Render; el cambio del dominio se hace al final con aprobación |
| Catálogo de casos pobre ⇒ informe genérico | Borrador incluido; JHERZ lo valida antes de T04 |
| WeasyPrint en Windows | Correr en Docker; en Windows las pruebas de PDF se marcan `-m pdf` |
| Política de datos sin aprobar | Bloquea el paso a producción (D8), no el desarrollo |
| Informe enviado a un correo ajeno | Snapshot sin sobrescribir, 3 por correo en 24 h, aviso "si no lo solicitaste", botón "No lo solicité / eliminar mis datos", un solo recordatorio; contenido y ofertas solo con correo verificado |
| Doble envío si el worker cae a mitad | Reserva de 10 min, trabajo fuera de la transacción, clave de idempotencia del proveedor |
| Migración que solo funciona en Docker | Misma base por `migrar.py` en todos los entornos; T07b contra Render Postgres |
