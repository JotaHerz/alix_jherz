# ADR-004 · Despliegue y servicios genéricos del diagnóstico público

**Estado:** propuesta (D2 resuelta: Render + DNS en Google; faltan D3, D4, D5) · 2026-11-03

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
| API + worker | **FastAPI en Docker** en un **Render Web Service** siempre encendido, `api.jherz.tech` | Un solo contenedor con API y worker; sin colas externas | Render Background Worker aparte si el worker crece |
| DNS | Registros en el DNS de Google del dominio: `jherz.tech` (actual), CNAME `api` → Render, SPF/DKIM/DMARC de Resend | El dominio ya está allí | Mover el DNS a otro proveedor (sin necesidad) |
| Base de datos | **Supabase Postgres** en `sa-east-1` con plan que no se pause | Postgres + pgvector gestionado, cerca de Colombia, cifrado en reposo | Postgres del mismo PaaS |
| Trabajos | Tabla `trabajos` (outbox) + `FOR UPDATE SKIP LOCKED` | Reintentos y trazabilidad sin Redis | Celery/RQ (piezas extra sin necesidad) |
| PDF | Jinja2 + **WeasyPrint** | HTML/CSS con la marca; SVG del radar | ReportLab (maquetar a mano) |
| Correo | **Resend** con dominio `jherz.tech` (SPF, DKIM, DMARC) | API simple y webhooks de rebote | Amazon SES (más barato a volumen, más configuración) |
| Agenda | **Cal.com** con webhook firmado | Metadatos por cita para asociar el diagnóstico | Calendly (webhooks según plan) |
| Anti-bot | **Cloudflare Turnstile** + campo trampa + límite por IP en memoria | Invisible para usuarios legítimos (REQ-3.7) | hCaptcha |
| Admin | Sesión propia (argon2 + cookie segura), un solo administrador | Sin dependencia de DNS ni de un proveedor de identidad | Cloudflare Access si el DNS pasa por Cloudflare |
| Analítica | Tabla `eventos_embudo` propia, sin cookies | Cero datos personales (REQ-9.x) | Plausible/Umami |

Nuevas dependencias de Python: `jinja2`, `weasyprint`, `argon2-cffi`, `httpx` (pasa de dev
a principal). Frontend: `astro`, `@astrojs/react`, `react`, `vitest`, `@playwright/test`.

## Por verificar antes de T21 (no lo afirmo: los planes cambian)
- Precio vigente y límites del plan elegido en Render (web service siempre encendido), Supabase, Resend y Cal.com.
- Dónde se administra exactamente el DNS (Google Cloud DNS o el registrador al que migró Google Domains) y quién tiene acceso.
- Que el plan de Cal.com elegido incluya webhooks.
- Transferencia internacional de datos (Supabase y Resend fuera de Colombia): debe quedar
  declarada en la política (D8).

## Consecuencias
- El límite por IP en memoria vale con **una** instancia; si se escala, mover a Postgres.
- La consola de ALIX (feature 002) reutiliza este despliegue y agrega autenticación por organización.
