# ADR-004 · Despliegue y servicios genéricos del diagnóstico público

**Estado:** aceptada (D2, D3, D4 y D5 resueltas; D3 cambiada por Jacob el 2026-11-06: todo en Render, sin Supabase) · 2026-11-06

## Contexto
Atributos que mandan: privacidad (Ley 1581), LCP < 2,5 s, informe < 5 min p95, costo
bajo para un emprendimiento que empieza. El backend necesita Docker (WeasyPrint usa
librerías del sistema) y un proceso que corra trabajos en segundo plano. La landing
actual ya corre en **Render** y el DNS de `jherz.tech` está en Google: un solo proveedor
para landing y API simplifica la operación.

## Decisión

| Capa | Elección | Por qué | Alternativa |
|---|---|---|---|
| Landing | **Astro** estático + isla React, en **Render Static Site** (reemplaza el sitio actual) | HTML sin JS en la home ⇒ LCP; mismo proveedor que hoy | Vercel (otro proveedor que operar) |
| API + worker | **FastAPI en Docker** en un **Render Web Service** siempre encendido, `api.jherz.tech`, con **un solo proceso** de uvicorn y una instancia; health check en `/publico/salud` | Un solo contenedor con API y worker; sin colas externas | Render Background Worker aparte si el worker crece |
| DNS | Registros en el DNS de Google del dominio: `jherz.tech` (actual), CNAME `api` → Render, SPF/DKIM/DMARC de Resend | El dominio ya está allí | Mover el DNS a otro proveedor (sin necesidad) |
| Base de datos | **Render Postgres 16** de pago en `virginia`, la misma región de la API; conexión interna con `PGSSLMODE=require` y sin acceso externo (`ipAllowList: []`); extensiones `vector`, `pgcrypto` y `citext` en `000_base.sql` | Un solo proveedor; el registro hace unas 25 idas y vueltas a la base, así que debe estar junto a la API, y Render no tiene región en Sudamérica; cifrado en reposo | Supabase `us-east-1`; Supabase `sa-east-1` quedó descartado: unos 3 s de red estimados frente a la meta de 3 s |
| Trabajos | Tabla `trabajos` (outbox) + `FOR UPDATE SKIP LOCKED` solo para reservar 10 min en una transacción corta; PDF y envío fuera de ella | Reintentos y trazabilidad sin Redis ni bloqueos largos | Celery/RQ (piezas extra sin necesidad) |
| PDF | Jinja2 + **WeasyPrint** | HTML/CSS con la marca; SVG del radar | ReportLab (maquetar a mano) |
| Correo | **Resend** con dominio `jherz.tech` (SPF, DKIM, DMARC); clave de idempotencia = id del trabajo; webhook de rebote firmado | API simple y webhooks de rebote | Amazon SES (más barato a volumen, más configuración) |
| Agenda | **Cal.com** con webhook firmado | Metadatos por cita para asociar el diagnóstico | Calendly (webhooks según plan) |
| Anti-bot | **Cloudflare Turnstile** + campo trampa + límite por IP en memoria (IP = posición `ALIX_IP_SALTOS_PROXY` de `X-Forwarded-For` desde la derecha) + máximo 3 diagnósticos por correo cada 24 h | Invisible para usuarios legítimos (REQ-3.7, 3.10) | hCaptcha |
| Admin | Sesión propia (argon2 + cookie segura), un solo administrador | Sin dependencia de DNS ni de un proveedor de identidad | Cloudflare Access si el DNS pasa por Cloudflare |
| Analítica | Tabla `eventos_embudo` propia, sin cookies | Cero datos personales (REQ-9.x) | Plausible/Umami |

Nuevas dependencias de Python: `jinja2`, `weasyprint`, `argon2-cffi`, `httpx` (pasa de dev
a principal). Frontend: `astro`, `@astrojs/react`, `react`, `vitest`, `@playwright/test`.
Solo desarrollo: `@axe-core/playwright`, para que la accesibilidad de T19 sea una prueba y no una revisión subjetiva.

## Por verificar antes de T21 (no lo afirmo: los planes cambian)
- Precio vigente y límites del plan elegido en Render (web service y Postgres), Resend y Cal.com.
- [VERIFICAR en T07b] Que el usuario por defecto de Render Postgres pueda ejecutar `CREATE EXTENSION`: la doc lista las tres extensiones, pero no aclara ese permiso.
- Verificado en la doc de Render (2026-11-06): regiones Oregon, Ohio, Virginia, Frankfurt y Singapur, sin cambio posterior; respaldo continuo con recuperación de los últimos 3 días en Hobby y 7 en Pro; sin respaldo si se borra la instancia; Hobby incluye 2 dominios y cada adicional cuesta 0,25 USD al mes; desde Pro, Render registra la URL de cada petición, y las rutas de ALIX llevan tokens: revisarlo antes de subir a Pro.
- Dónde se administra exactamente el DNS (Google Cloud DNS o el registrador al que migró Google Domains) y quién tiene acceso.
- Que el plan de Cal.com elegido incluya webhooks.
- [VERIFICAR en T21] Qué posición de `X-Forwarded-For` trae la IP real del visitante. La doc de Render no lo aclara (revisada el 2026-11-04) y un usuario del foro reporta que el último valor es del proxy, sin que se haya podido leer el hilo completo. Se prueba en staging con una cabecera falsa y se ajusta `ALIX_IP_SALTOS_PROXY`. Si el valor es incorrecto: con muy pocos saltos, varios visitantes comparten contador y reciben 429; con demasiados, un bot evade el límite. Si se activa el proxy de una cuenta propia de Cloudflare, se repite la prueba porque cambia la cadena.
- Verificado en la doc de Resend y Svix (2026-11-04): `Idempotency-Key` de hasta 256 caracteres, guardada 24 horas; con otro contenido bajo la misma clave responde 409 `invalid_idempotent_request`, por eso cada reintento arma un correo idéntico. El webhook usa firma de Svix (`svix-id`, `svix-timestamp`, `svix-signature`, HMAC-SHA256 de `id.marca.cuerpo`) y su evento de rebote es `email.bounced`. Las etiquetas (`tags`) vuelven en el webhook y ubican el diagnóstico. Ninguna página fija la tolerancia de la marca de tiempo: se usan 5 minutos. [VERIFICAR en T21] Que el webhook real traiga las etiquetas y pase la firma.
- Verificado en la doc de Cal.com (2026-11-05): cabecera `X-Cal-Signature-256`, HMAC-SHA256 sobre el cuerpo crudo; eventos `BOOKING_CREATED`, `BOOKING_RESCHEDULED` y `BOOKING_CANCELLED`; `rescheduleUid` trae la cita anterior; la dirección del webhook debe ser HTTPS, y sin localhost ni IP privadas. [VERIFICAR en T21] La doc no aclara: que la firma vaya en hexadecimal (asumido), que `metadata[diagnostico_id]` de la URL vuelva en `payload.metadata` (de eso depende asociar la cita) ni que el plan gratuito incluya webhooks. No trae marca de tiempo: una firma se puede repetir, y el registro de citas es idempotente.
- Transferencia internacional de datos (Render y Resend fuera de Colombia): debe quedar
  declarada en la política (D8).

## Memoria de la API (medida el 2026-11-06)
En la imagen de producción con límite de 512 MB: 52 MB en reposo y pico de 251 MB con un PDF y dos verificaciones argon2 a la vez. Alcanza el plan `0.5c-512mb`. No incluye tráfico real ni conexiones a la base: revisar el uso en staging.

## Consecuencias
- El límite por IP en memoria vale con **un** proceso en **una** instancia; si se escala, mover a Postgres.
- La consola de ALIX (feature 002) reutiliza este despliegue y agrega autenticación por organización.
