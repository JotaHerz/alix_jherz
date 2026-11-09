# ADR-005 · La consola del consultor vive en `/admin`, renderizada en el servidor y con progreso por SSE

**Estado:** aceptada por delegación de Jacob ("toma la decisión", 2026-11-08) · Spec: `specs/002-consola-consultor/spec.md` v0.1 (D1 y D3 con su valor por defecto)

## Contexto
La spec 002 pide una consola para el consultor JHERZ con sesión obligatoria (REQ-1.1, 1.2).
Hoy existen dos superficies:
- `/admin`: tiene sesión de administrador (argon2, cookie firmada `HttpOnly`, `Secure`,
  `SameSite=Strict`, `path=/admin`) y páginas Jinja2.
- La consola original (`/organizaciones/...`): no tiene autenticación y está apagada en
  producción (ADR-003).

La constitución (principio 6) solo permite `/publico/*` y `/admin/*` en producción.
Un turno de ALIX puede tardar decenas de segundos, porque hace varias llamadas a Claude
con herramientas, y la spec exige una primera señal de progreso en ≤ 2 s (no funcional "Tiempo").

## Decisión
1. **Rutas bajo `/admin/organizaciones/...`**, protegidas por la misma dependencia de sesión
   que el resto de `/admin`. El principio 6 no cambia: la consola nueva es parte de `/admin`.
2. **Una sola cuenta de consultor (D3).** La identidad que se registra en aprobaciones,
   requerimientos y eliminaciones es `ADMIN_CORREO`, la misma que ya usa la conversión de leads.
   Nunca se toma un `aprobado_por` enviado por el cliente HTTP (REQ-1.3).
3. **Páginas Jinja2 renderizadas en el servidor**, con el mismo `admin_base.html.j2`. Solo hay
   JavaScript propio, sin librerías, en dos lugares: la conversación y la carga de archivos.
4. **Progreso por Server-Sent Events.** `POST .../conversar` responde `text/event-stream`.
   El turno corre en un hilo propio y publica eventos en una cola: `inicio`, `herramienta`,
   `respuesta` y `error`. El turno termina y se guarda aunque el navegador se desconecte (caso límite
   "la sesión expira a mitad de un turno").
5. **Un turno a la vez por organización**, con un candado en la base (`organizaciones.turno_desde`),
   tomado con un `UPDATE` condicional que vence a los 10 minutos.
   No se usa un candado en memoria: sobreviviría mal a un reinicio y no sirve si algún día hay dos procesos.
6. **Protección CSRF adicional:** toda petición que cambia estado en `/admin` exige
   `Origin` (o `Referer`) igual a `ALIX_URL_PUBLICA`. `SameSite=Strict` ya cubre los navegadores
   actuales; el chequeo cubre navegadores viejos y errores de configuración.
7. **Se retira la consola sin autenticación** (`app/api/consola.py`) cuando la nueva cubra sus
   funciones. Su lógica pasa a un servicio (`app/consola/`) que usa el router nuevo.
   `ALIX_HABILITAR_CONSOLA` queda solo para `/docs` en desarrollo.

## Alternativas consideradas
- **Aplicación aparte en `frontend/consola` (Astro o React):** hace falta compilarla, configurar
  CORS o un proxy, mover la cookie de `path=/admin` y crear un segundo despliegue. No aporta nada para un
  solo usuario interno. Se reconsidera cuando llegue el portal del cliente. Descartada por ahora.
- **Rutas nuevas fuera de `/admin` (por ejemplo `/consola`):** obliga a cambiar el principio 6 y
  a duplicar la sesión. Descartada.
- **Sondeo periódico en lugar de SSE:** exige guardar el progreso parcial en la base y añade
  latencia. SSE no necesita dependencias, porque Starlette trae `StreamingResponse`. Descartado.
- **WebSocket:** permite comunicación en ambos sentidos, que aquí no hace falta. Además complica el proxy
  y la sesión. Descartado.
- **Turno dentro de la petición, sin hilo:** si el navegador se desconecta, el turno queda a medias y
  sin guardar. Descartado.

## Consecuencias
- No se agregan dependencias ni despliegues. La consola sale con la misma imagen de la API.
- El hilo del turno ocupa un hilo del proceso durante el turno. Con un solo consultor no hay
  contención, pero con varios consultores habrá que medirlo.
- Si un turno falla a mitad, los entregables que ALIX ya registró se conservan, porque son útiles y
  tienen fuente, pero los mensajes del turno no se guardan (REQ-5.6). ALIX los ve con
  `ver_registros` en el turno siguiente.
- Al retirar `consola.py` hay que actualizar la regla 9 de CLAUDE.md y el ADR-003.
- En plan Pro, Render registra la URL de cada petición. Las rutas de la consola solo llevan ids, no
  datos personales.
