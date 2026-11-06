# Spec 001 — Diagnóstico gratuito de madurez digital e IA en la landing de JHERZ.TECH

Estado: borrador para aprobación
Versión: 0.5 · Fecha: 2026-11-03 · Responsable: Jacob Henríquez (JHERZ.TECH)
Producto: puerta de entrada pública de **ALIX**. El diagnóstico gratuito es el estado
`previo_al_plan` de ALIX expuesto en la landing; el producto pagado es ALIX por plan
(Esencial, Profesional, Empresarial) acompañado por un consultor JHERZ.

## Cambios de versión

La v0.1 se escribió sin conocer el motor de ALIX. Esta versión la alinea con él. Nada
cambia en silencio: cada ajuste está aquí y en las decisiones D1–D10. C1–C9 vienen de la v0.1
(30-oct), C10–C31 de la v0.4 y C32–C35 de la v0.5, con la referencia a la revisión del 2026-11-03
(P = pregunta, rev. C = contradicción, R = riesgo). "C8" en otros documentos es siempre la fila C8 de esta tabla.

| # | Antes | Ahora | Por qué |
|---|---|---|---|
| C1 | Instrumento propio, 6 dimensiones [SUPUESTO] | Se usa `encuesta/madurez_digital.yaml` de ALIX: 7 dimensiones + **IA y gobierno de datos** (D1, ya agregada) = 8 | Una sola fuente de verdad del método (regla 2 de CLAUDE.md). La v0.1 preguntaba si existía un borrador: existe |
| C2 | Índice 0–100 con pesos propios | Índice 0–100 = `(indice_global − 1) / 4 × 100`, derivado del puntaje 1–5 de ALIX | Mismo motor para lead y para cliente; sin doble cálculo |
| C3 | Niveles Inicial…Optimizado [SUPUESTO] | Niveles de `metodologia/rubricas/madurez.yaml`: Inicial, Exploratorio, Definido, Integrado, Optimizado | Ya definidos en la rúbrica |
| C4 | "3 bloqueantes" sin regla | Bloqueantes = las 3 **rutas de criticidad** más altas (`rutas/criticidad.py`) | Regla ya probada y determinística |
| C5 | Matriz impacto/esfuerzo sin regla | Se reutiliza `portafolio/priorizacion.py` (cuadrantes y pesos de `rubricas/priorizacion.yaml`) | Misma lógica que la fase 3 de ALIX |
| C6 | Dolor en texto libre | Selección múltiple de procesos (REQ-2.4), cada opción mapeada a rutas; texto libre opcional y acotado | Respuestas cerradas, menos datos personales, sin inyección de texto |
| C7 | — | **HU-10**: el administrador convierte un diagnóstico en organización de ALIX sin repetir la encuesta | Puente comercial lead → cliente |
| C9 | Landing nueva en Vercel [D2 por defecto] | La landing actual corre en **Render** (sitio estático "en construcción") y el dominio `jherz.tech` tiene su DNS en Google: la nueva landing reemplaza ese sitio en Render | Decisión de Jacob, 2026-11-03 |
| C8 | — | Las rutas de consola de ALIX (`/organizaciones/...`) no se exponen en producción hasta tener autenticación (feature 002) | Hoy no tienen autenticación |
| C10 | Relevancia ×1,5 con palabras clave sobre todo `ctx_*` | Solo las `rutas:` de las opciones elegidas en `ctx_objetivo` y `ctx_dolores`, más palabras clave sobre `ctx_dolor`. Sector, tamaño, rol y plazo no influyen | P1, rev. C1: "Manufactura" activaba `procesos` por la subcadena "factura" |
| C11 | Opciones sin rutas definidas | Mapeo opción → rutas aprobado (plan §4); "Reducir costos" → solo `procesos` | P2 |
| C12 | `ctx_dolor` visible en la landing | `publica: false`, `obligatoria: false`; `/publico/encuesta` la excluye: 23 preguntas públicas | P3, rev. C19: menos datos personales y opciones cerradas |
| C13 | Opciones como etiquetas | Opciones `{id, etiqueta, rutas}`; se guarda el `id`; catálogo y encuesta comparten ids | rev. C2 |
| C14 | Respuestas múltiples guardadas como texto; `obligatoria` en dos tareas; `completa` siempre falso | JSON de ida y vuelta con prueba; `obligatoria` solo en T02, con `ctx_dolores` opcional (0–3); `completa` se corrige en T02 | rev. C3, C4, C5 |
| C15 | Índice con `round` | `floor((g − 1) / 4 × 100)`; nivel = `int(g)`; borde 2,98 → 49 / nivel 2 | rev. C6: 2,98 daba 50 con nivel 2 |
| C16 | Siempre 3 bloqueantes | Solo rutas ≥ media; si no hay, "sin bloqueantes significativos" | rev. C7: con todo en 5 eran rutas de criticidad 0 |
| C17 | Todo-1 "solo habilitación"; todo-5 "escalamiento" | Todo-1: ningún caso tipo `ia` y ≥ 1 de habilitación. Todo-5: ningún caso de habilitación | rev. C8: el catálogo no cumplía la regla anterior |
| C18 | Afinidad por rutas; pesos sin ubicar | Coincidencia directa con `dolores` del caso + criticidad de sus rutas; campo `sectores`; pesos, desempate y rango ±30 % en `casos_uso.yaml` (`seleccion:`) | rev. C9, C10 |
| C19 | Versión del motor parcial | `version` + `sha256[:12]` de encuesta, madurez, priorizacion, rutas, carga, casos_uso, informe y lead_score | rev. C11: cambiar la matriz o el plan recomendado no cambiaba la versión |
| C20 | `diagnosticar(respuestas, fuentes)` | Sin parámetro `fuentes` | rev. C12 |
| C21 | Solo se apagaba la consola | En producción solo `/publico/*` y `/admin/*`; el resto apagado, incluida la documentación de la API | rev. C13 |
| C22 | Recomendación de plan en la consola | En `GET /admin/diagnosticos/{id}`; T13 se prueba con la consola apagada | rev. C14 |
| C23 | Informe y contacto comercial sin separar | (1) Obligatoria: informe + contacto sobre ESTE diagnóstico. (2) Opcional: contenido futuro con doble opt-in. [VALIDAR LEGAL D8] | rev. C15 |
| C24 | Origen del texto de autorización sin definir | El servidor lo resuelve por versión desde `politicas/autorizacion.yaml` | rev. C16 |
| C25 | Supresión ambigua | Se borran filas de prospecto y autorizaciones; se conserva hash del correo + fecha de la solicitud atendida. [VALIDAR LEGAL D8] | rev. C17 |
| C26 | Rebote sin mecanismo | Webhook de rebote en T10 | rev. C18 |
| C27 | Upsert de prospectos; derechos sin verificar identidad | Sin doble confirmación para el informe, pero con snapshot por diagnóstico, máximo 3 por correo cada 24 h, correo verificado por enlace firmado, derechos por enlace firmado y aviso "si no lo solicitaste" | R1: cualquiera puede escribir un correo ajeno |
| C28 | Turnstile antes de la idempotencia | Idempotency-Key + hash del cuerpo antes de Turnstile; hash distinto ⇒ 422 | R2: el token es de un solo uso |
| C29 | IP sin definir tras el proxy; un proceso sin documentar | IP = valor de `X-Forwarded-For` en la posición `ALIX_IP_SALTOS_PROXY` desde la derecha (por defecto 1, el último). La doc de Render no lo aclara (2026-11-04): se confirma con una cabecera falsa en staging antes de producción (T21); un proceso documentado; pruebas con cabeceras falsificadas | R3; decisión de Jacob el 2026-11-04 |
| C30 | Bloqueo durante PDF y envío | Reserva de 10 min en transacción corta; PDF y envío fuera; clave de idempotencia = id del trabajo [VERIFICAR en Resend]; columna `enviado` para el p95 | R4 |
| C31 | Base creada solo por Docker | `000_base.sql` con extensiones, `migrar.py` crea `migraciones`, Docker no monta `esquema.sql`, modo de conexión definido, tarea T07b contra Render Postgres | R5 |
| C32 | Verificación solo por el enlace del informe; recordatorio solo con correo verificado (parte de C27) | PDF adjunto, sin informe en línea. El correo lleva "Agendar" (verifica), "Confirmar suscripción" (solo si eligió la finalidad 2) y "No lo solicité / eliminar mis datos". El recordatorio único va en la finalidad 1 sin exigir verificación, con aviso "si no lo solicitaste" y enlace para detener los envíos. La verificación sigue obligatoria para la finalidad 2 y los derechos, y suma al lead score. El botón de agendar de la pantalla de resultado no verifica | Respuesta 1 de Jacob: pocos abrirían un enlace teniendo el PDF adjunto, y el recordatorio se perdería |
| C33 | Abrir el enlace firmado cambiaba el estado | Los GET de enlaces firmados solo muestran la página. Verificar, suscribirse o confirmar derechos exige un POST desde un botón explícito | Respuesta 2 de Jacob: los filtros de correo abren enlaces solos |
| C34 | Finalidad 1: informe + contacto sobre este diagnóstico. Finalidad 2: contenido futuro (C23) | Finalidad 1 (obligatoria): informe + coordinación de la sesión de devolución + un recordatorio; en la sesión se pueden presentar servicios de JHERZ.TECH relacionados con los resultados. Finalidad 2 (opcional, doble opt-in): contenido y ofertas de otros servicios. Textos en `politicas/autorizacion.yaml`. [VALIDAR LEGAL D8] | Respuesta 3 de Jacob |
| C35 | Lead score con tamaño 30, rol 25, plazo 25, madurez 20 | Tamaño 25, rol 25, plazo 25, madurez 15, `correo_verificado` 10 (ajustable). Se calcula al registrar con verificado = 0 y se recalcula al verificar; la notificación lleva el puntaje inicial y `/admin` muestra el actual | D7, decisión de Jacob |
| C36 | `ctx_tamano` con 5 rangos: 1-10, 11-50, 51-200, 201-1000, Más de 1000 | 4 rangos: 1-20, 21-250, 251-1000, Más de 1000. Factores del lead score 0,25, 0,5, 0,75 y 1. Plan mínimo de 21-250: Profesional, aprobado por Jacob. El catálogo toma los valores de 1-10, 51-200 y 201-1000 y se revisan al validarlo (T04) | Decisión de Jacob |

## Contexto y objetivo

Las organizaciones experimentan con IA sin una lectura estructurada de su punto de
partida. JHERZ.TECH necesita un mecanismo de captación que entregue valor real y
gratuito y que genere conversaciones comerciales calificadas para vender ALIX y el
acompañamiento JHERZ.

La landing de JHERZ.TECH aloja un cuestionario de autodiagnóstico. ALIX calcula el
índice de madurez, las rutas críticas, sugiere casos de uso con su valor estimado,
envía un informe por correo a quien se registra y lo invita a agendar una sesión.

**Cómo sabremos que funcionó:** % de visitantes que inician; % de quienes inician que
completan y se registran; % de registrados que agendan. Metas: [NECESITA ACLARACIÓN D9].

**Regla de valor:** el diagnóstico entrega el **qué** (dónde estás, qué oportunidades
tienes). El **cómo** (documentos, portafolio priorizado con costos, plan por olas,
medición de valor) es ALIX con plan pagado.

**Sin LLM en el flujo público:** todo el diagnóstico es determinístico; no hay
llamadas a Claude desde la landing (costo cero por diagnóstico y sin superficie de
inyección de prompts).

## Actores

- **Visitante:** directivo o líder de proceso de cualquier sector.
- **Prospecto registrado:** visitante que completó el cuestionario y autorizó el tratamiento.
- **Administrador (Jacob / consultor JHERZ):** revisa leads, prepara la sesión y convierte leads en organizaciones de ALIX.

## Definiciones

- **Puntaje por dimensión:** promedio 1–5 de sus preguntas de escala (`encuesta/puntuacion.py`).
- **Índice de madurez:** 0–100, `floor((g − 1) / 4 × 100)`, con `g = indice_global`. Se calcula con enteros, `(round(g × 100) − 100) // 4`, porque con decimales binarios la expresión falla en 16 valores (`g = 1,2` daría 4 en lugar de 5).
- **Nivel:** `int(indice_global)` → nombre en `rubricas/madurez.yaml` (1 Inicial … 5 Optimizado). Equivale a tramos 0–24, 25–49, 50–74, 75–99, 100. Borde de referencia: `g = 2,98` → índice 49, nivel 2.
- **Bloqueante:** ruta de criticidad de nivel media, alta o crítica. Se muestran hasta 3, las más críticas. Si no hay ninguna, se muestra "sin bloqueantes significativos".
- **Correo verificado:** el titular pulsó un botón explícito (POST) en la página de un enlace firmado enviado a su correo (HMAC con expiración): "Confirmar y agendar" o "Confirmar suscripción". Abrir el enlace (GET) no verifica.
- **Ruta de criticidad:** ver `docs/proceso-carga-y-rutas.md` §1.
- **Caso de uso sugerido:** elemento de `metodologia/catalogo/casos_uso.yaml` (curado por JHERZ) con `sectores`, rutas, `dolores`, nivel mínimo/máximo, valor, esfuerzo, adopción, riesgo y supuestos de ahorro.
- **Lead score:** 0–100 interno (`politicas/lead_score.yaml`). Nunca se muestra al prospecto.
- **Versión del motor:** `version` + `sha256[:12]` de encuesta, madurez, priorizacion, rutas, carga, casos_uso, informe y lead_score, más la versión del código, registrados con cada diagnóstico.

## Historias de usuario y requisitos

### HU-1 (P1) Entender en segundos qué obtengo y cuánto tarda

- **REQ-1.1** La landing deberá presentar, en este orden: propuesta de valor; qué recibe el usuario (índice, rutas críticas, casos de uso con valor estimado, informe PDF); tiempo estimado; cómo funciona (3 pasos); resumen del método JHERZ (D10); qué es ALIX; preguntas frecuentes (incluida "¿qué hacen con mis datos?"); llamado a iniciar.
- **REQ-1.2** El botón "Iniciar diagnóstico" deberá ser visible sin desplazamiento en 360×640 y 1366×768.
- **REQ-1.3** Todas las pantallas deberán mostrar un enlace a la política de tratamiento de datos.

### HU-2 (P1) Responder un cuestionario corto y relevante

- **REQ-2.1** CUANDO el visitante inicia, el sistema deberá pedir primero sector (lista cerrada con "Otro"), tamaño (rangos de `ctx_tamano`) y rol del respondiente.
- **REQ-2.2** El sistema deberá presentar las preguntas públicas agrupadas por sección de la encuesta, con opciones cerradas, indicando el progreso (sección x de n y %). Total: 23 preguntas públicas (la encuesta tiene 24; `ctx_dolor` no es pública).
- **REQ-2.3** CUANDO el visitante selecciona su sector, el sistema deberá usarlo para elegir los casos de uso. Las preguntas de madurez son comunes a todos los sectores.
- **REQ-2.4** El sistema deberá incluir una pregunta de selección múltiple (0 a 3 opciones) sobre los procesos que más tiempo consumen o más errores generan; cada opción declara las rutas que eleva.
- **REQ-2.5** El sistema deberá permitir volver a la pregunta anterior sin perder respuestas.
- **REQ-2.6** SI el visitante intenta avanzar sin responder una pregunta obligatoria, ENTONCES el sistema deberá indicarlo junto a la pregunta y no avanzar.
- **REQ-2.7** MIENTRAS el cuestionario esté en curso en el mismo navegador, el sistema deberá conservar las respuestas al recargar (almacenamiento local, sin datos personales, borrado al registrarse).
- **REQ-2.8** El sistema deberá generar el formulario a partir de la encuesta servida por la API, sin preguntas escritas en el frontend.
- **REQ-2.9** `/publico/encuesta` deberá excluir las preguntas con `publica: false` y los campos internos, como las `rutas:` de cada opción.
- **REQ-2.10** La relevancia de una ruta deberá depender solo de las `rutas:` de las opciones elegidas en `ctx_objetivo` y `ctx_dolores` y de las palabras clave sobre `ctx_dolor`. Sector, tamaño, rol y plazo no influyen.

### HU-3 (P1) Registrarme sabiendo para qué se usan mis datos

- **REQ-3.1** CUANDO el visitante responde la última pregunta, el sistema deberá pedir: nombre, correo, organización, cargo, ciudad y teléfono (opcional).
- **REQ-3.2** El sistema deberá pedir autorización expresa (Ley 1581 de 2012) con casilla no premarcada, finalidad 1 obligatoria (informe, coordinación de la sesión de devolución y un recordatorio; en la sesión se pueden presentar servicios de JHERZ.TECH relacionados con los resultados) y enlace a la política. Los textos viven en `politicas/autorizacion.yaml`. [VALIDAR LEGAL D8]
- **REQ-3.3** SI no hay autorización, ENTONCES el sistema deberá impedir el registro y explicar que es necesaria para enviar el informe.
- **REQ-3.4** CUANDO el registro se completa, el sistema deberá guardar evidencia: fecha y hora UTC, versión de la autorización, texto exacto y finalidades aceptadas. El servidor resuelve el texto por versión desde `politicas/autorizacion.yaml`; nunca lo acepta del cliente.
- **REQ-3.5** El sistema deberá ofrecer una casilla separada y opcional para la finalidad 2 (contenido y ofertas de otros servicios), con doble opt-in: solo se envía tras pulsar "Confirmar suscripción" en la página de un enlace firmado, lo que también verifica el correo. [VALIDAR LEGAL D8]
- **REQ-3.6** SI el correo no tiene formato válido, ENTONCES el sistema deberá mostrar el error junto al campo (validado también en el servidor).
- **REQ-3.7** El sistema deberá rechazar envíos automatizados sin pasos visibles para usuarios legítimos (verificación invisible + campo trampa + límite por IP), con desafío visible solo ante tráfico sospechoso.
- **REQ-3.8** Las respuestas viajan al servidor solo en el registro; el servidor recalcula todo (el resultado nunca se acepta desde el cliente).
- **REQ-3.9** CUANDO el registro se completa, el sistema deberá guardar los datos de registro como un snapshot del diagnóstico. Está prohibido sobrescribir datos de `prospectos`.
- **REQ-3.10** SI un correo ya tiene 3 diagnósticos en las últimas 24 horas, ENTONCES el sistema deberá rechazar uno nuevo.
- **REQ-3.11** El sistema deberá comprobar `Idempotency-Key` y el hash del cuerpo antes de validar Turnstile. Misma clave y mismo hash: devuelve el resultado guardado. Hash distinto: 422.

### HU-4 (P1) Ver un resumen inmediato

- **REQ-4.1** CUANDO el registro se completa, el sistema deberá mostrar índice, nivel, radar por dimensión, hasta 3 bloqueantes (solo nombre y nivel) o el mensaje "sin bloqueantes significativos", y el aviso de que el informe fue enviado.
- **REQ-4.2** La pantalla de resultado deberá mostrar el llamado "Agendar sesión de devolución".
- [SUPUESTO] Casos de uso, matriz y valor solo van en el informe.

### HU-5 (P1) Recibir un informe útil

- **REQ-5.1** CUANDO el registro se completa, el sistema deberá generar un PDF con la marca JHERZ.TECH y enviarlo al correo con: (a) índice, nivel y radar; (b) fortalezas (2 dimensiones más altas) y brechas por dimensión; (c) hasta 3 bloqueantes con su explicación, o "sin bloqueantes significativos"; (d) 3 a 5 casos de uso; (e) matriz impacto/esfuerzo de esos casos; (f) valor estimado; (g) checklist de riesgos (datos personales, uso no controlado de IA, proveedores, supervisión humana); (h) hoja de ruta 30-60-90 genérica según nivel; (i) llamado a agendar.
- **REQ-5.2** El valor de cada caso deberá calcularse como `horas_ahorradas_mes = horas_tarea_mes × porcentaje_ahorro` y `valor_mes = horas_ahorradas_mes × costo_hora`, con valores de referencia del catálogo por tamaño de organización, mostrando fórmula y supuestos. [SUPUESTO D6: no se piden al usuario]
- **REQ-5.3** Toda estimación deberá rotularse "orientativa" y no presentarse como promesa.
- **REQ-5.4** SI el envío falla, ENTONCES el sistema deberá reintentar al menos 3 veces con espera creciente; si persiste, marcar el diagnóstico como `informe_no_entregado` y notificar al administrador. SI llega un rebote por el webhook del proveedor, ENTONCES deberá marcarlo y notificar igual.
- **REQ-5.5** Mismas respuestas + misma versión del motor ⇒ mismo índice, nivel, rutas, casos de uso y valores.
- **REQ-5.6** Cada diagnóstico deberá registrar la versión del motor (ver Definiciones).
- **REQ-5.7** El PDF no se almacena: se regenera desde el diagnóstico guardado cuando se necesite. No hay informe en línea para el titular.
- **REQ-5.8** El correo del informe deberá llevar el PDF adjunto (REQ-5.1) y estos botones con enlace firmado (HMAC con expiración): "Agendar"; "Confirmar suscripción", solo si eligió la finalidad 2; y "No lo solicité / eliminar mis datos". CUANDO el titular confirma con POST en la página de "Agendar" o de "Confirmar suscripción", el sistema deberá marcar el correo como verificado.
- **REQ-5.9** Cada correo deberá incluir el aviso "si no lo solicitaste" y el botón "No lo solicité / eliminar mis datos". El recordatorio y los correos de la finalidad 2 incluyen además un enlace firmado para detener los envíos.
- **REQ-5.10** Los GET de enlaces firmados no deberán cambiar ningún estado: solo muestran la página. Verificar, suscribirse, confirmar derechos o detener envíos exige un POST desde un botón explícito.

### HU-6 (P1) Agendar la sesión fácilmente

- **REQ-6.1** El sistema deberá ofrecer el agendamiento desde la pantalla de resultado y desde el correo, con disponibilidad real del calendario de JHERZ y el diagnóstico prellenado. Desde el correo pasa por la página del enlace firmado y su botón "Confirmar y agendar", que verifica el correo; el botón de la pantalla de resultado no verifica.
- **REQ-6.2** CUANDO el prospecto agenda, el sistema deberá asociar la cita al diagnóstico y mostrarla al administrador.
- **REQ-6.3** SI el prospecto no agenda en 3 días y no ha detenido los envíos, ENTONCES el sistema deberá enviar un único recordatorio, cubierto por la finalidad 1 de REQ-3.2. No requiere correo verificado.
- **REQ-6.4** CUANDO el titular confirma detener los envíos, el sistema no deberá enviarle el recordatorio ni contenido u ofertas. Detener los envíos no verifica el correo.

### HU-7 (P2) Ver los leads calificados

- **REQ-7.1** CUANDO un prospecto se registra, el sistema deberá calcular el lead score con tamaño, rol, plazo declarado, nivel de madurez y correo verificado, con pesos en `politicas/lead_score.yaml`, y recalcularlo CUANDO el correo se verifica. Pesos iniciales, ajustables: tamaño 25, rol 25, plazo 25, madurez 15, correo verificado 10. Al registrar se calcula con verificado = 0; verificar suma exactamente el peso configurado.
- **REQ-7.2** CUANDO un prospecto se registra, el sistema deberá notificar al administrador con nombre, organización, sector, índice, lead score inicial, plan de ALIX recomendado y estado de agenda.
- **REQ-7.3** El administrador deberá poder listar diagnósticos, viendo el lead score actual, con filtros por sector, nivel, lead score actual y estado (registrado, informe entregado, informe no entregado, sesión agendada).
- **REQ-7.4** Solo el administrador autenticado deberá acceder a datos de leads.

### HU-8 (P2) Ejercer mis derechos como titular

- **REQ-8.1** El sistema deberá ofrecer un canal para consulta, actualización o supresión, indicado en la política y en cada correo. Cada solicitud se confirma con un botón en la página de un enlace firmado enviado al correo del titular; ese paso es su verificación y sin él no se atiende. "No lo solicité / eliminar mis datos" sigue este flujo: el POST de confirmación crea la solicitud de supresión y detiene los envíos mientras el administrador la resuelve.
- **REQ-8.2** CUANDO el administrador aprueba una supresión, el sistema deberá borrar las filas de prospecto, autorizaciones y snapshots del titular, conservar el hash del correo y la fecha de la solicitud atendida, y conservar respuestas anonimizadas solo si la política lo declara. [VALIDAR LEGAL D8]

### HU-9 (P2) Medir el embudo

- **REQ-9.1** El sistema deberá registrar, sin datos personales: visita, inicio, abandono por sección, registro completado, informe entregado, clic en agendar, sesión agendada.
- **REQ-9.2** El sistema deberá funcionar sin cookies de analítica; solo usa un identificador aleatorio de sesión en `sessionStorage`.

### HU-10 (P2) Convertir un lead en cliente de ALIX

- **REQ-10.1** CUANDO el administrador convierte un diagnóstico, el sistema deberá crear la organización en ALIX (sin plan), copiar sus respuestas de encuesta y mostrar la recomendación de plan en `GET /admin/diagnosticos/{id}`, sin pedir de nuevo la encuesta y con la consola apagada.
- **REQ-10.2** El sistema deberá registrar quién convirtió y desde qué diagnóstico.

## No funcionales (atributos de calidad)

| Atributo | Escenario medible | Cómo se verifica |
|---|---|---|
| Conversión/usabilidad | Cuestionario ≤ 10 min; usable desde 360 px; español neutro | Prueba con 3 personas cronometrada; Playwright en viewport 360 |
| Privacidad | Cifrado en tránsito y reposo; sin datos personales en logs ni eventos; secretos fuera del código; Ley 1581 | Revisión del subagente `revisor-datos-personales`; test que inspecciona logs |
| Rendimiento | LCP < 2,5 s en móvil 4G; resultado < 3 s tras registro; informe < 5 min p95 | Lighthouse (perfil móvil, T15 y T19); medición en staging (T21); métrica `enviado − creado` (T10) |
| Mantenibilidad del modelo | Preguntas, pesos, umbrales, catálogo y lead score son YAML versionado | Tests de referencia: mínimo, máximo, mixto, sector "Otro" |
| Costo | ≤ [NECESITA ACLARACIÓN D3] USD/mes para ≤ [D9] diagnósticos/mes | Tabla de costos en ADR-004 |

## Casos límite

- Mismo correo varias veces: nuevo diagnóstico con su propio snapshot, ligado al mismo prospecto sin sobrescribirlo; máximo 3 cada 24 h; se envía el más reciente.
- Correo escrito por un tercero: el informe y un único recordatorio se envían con el aviso "si no lo solicitaste" y el botón "No lo solicité / eliminar mis datos"; si lo confirma, no hay recordatorio; sin "Confirmar suscripción" no hay contenido ni ofertas.
- Un filtro de correo abre los enlaces: el GET no cambia nada; el correo sigue sin verificar.
- Todo en 1: índice 0, Inicial, ningún caso tipo `ia` y al menos uno de habilitación.
- Todo en 5: índice 100, Optimizado, ningún caso de habilitación, "sin bloqueantes significativos".
- Sector "Otro": casos transversales.
- Ningún proceso seleccionado (`ctx_dolores` es opcional): casos por sector, rutas y nivel.
- Empate de casos: según `seleccion:` en `casos_uso.yaml`; hoy, menor esfuerzo, luego mayor valor, luego `id` alfabético.
- Abandono a mitad: no se guarda nada personal; solo el evento de abandono.
- Correo rebotado: `informe_no_entregado` por webhook del proveedor (REQ-5.4).
- Doble clic en enviar: clave de idempotencia ⇒ un diagnóstico y un correo. Misma clave con otro cuerpo: 422.
- Respuesta fuera de escala u opción inexistente: 422 con el campo.
- `ctx_dolor` en la consola con más de 280 caracteres: se rechaza. `ctx_dolor` en el envío público: 422, porque no es pública.

## Fuera de alcance (esta iteración)

Conversación con ALIX desde la landing; narrativa por LLM; benchmark sectorial; módulos
sectoriales profundos (IPS); re-evaluación periódica; pagos y cuentas de cliente;
consola de ALIX para clientes (feature 002); idiomas distintos al español.

## Criterios de finalización

- Todos los REQ P1 con prueba automatizada en verde; motor con casos de referencia (mínimo, máximo, mixto, "Otro", caso `evals/casos/empresa_ficticia_01.yaml`).
- Demo en móvil y escritorio: landing → cuestionario → registro con autorización → resultado → informe en un correo real → cita visible para el administrador.
- Política de datos publicada y revisada por quien JHERZ designe (D8).
- Revisión de seguridad sin hallazgos críticos ni altos abiertos.

## Decisiones abiertas (con valor por defecto)

| ID | Pregunta | Valor propuesto (las tareas con ⛔ lo confirman con Jacob antes de empezar) |
|---|---|---|
| D1 | ¿Agregar la dimensión "IA y gobierno de datos" (3 preguntas) al método? | **Decidido 2026-11-03: sí.** Hecho en encuesta v2, rúbrica v2 y ruta `ia_gobierno` |
| D1b | ¿Tramos de nivel 0–24/25–49/50–74/75–99/100? | **Decidido 2026-11-03: sí**, con `floor` para que índice y nivel siempre coincidan |
| D2 | ¿Ya existe la landing de JHERZ.TECH? ¿En qué plataforma? | **Decidido 2026-11-03:** existe en Render, DNS en Google. Se reemplaza por la landing Astro en el mismo servicio de Render. Falta: acceso al repositorio actual |
| D3 | Presupuesto mensual y hosting del backend | **Decidido 2026-11-06, reemplaza lo decidido el 2026-11-05:** todo en Render, workspace Hobby: Static Site, API en Docker y Render Postgres de pago, en `virginia` (ADR-004). Falta fijar la cifra de presupuesto del NFR de costo |
| D4 | Remitente y dominio | **Decidido 2026-11-04:** `diagnostico@jherz.tech` vía Resend (Jacob delegó la decisión en Claude). Falta: cuenta de Resend y DNS verificado |
| D5 | Herramienta de agenda y duración | **Decidido 2026-11-05 por Jacob:** Cal.com, sesión de 30 min. Falta: cuenta, página de la sesión y confirmar que su plan incluya webhooks |
| D6 | Calculadora: ¿el usuario ingresa horas y costos? | No: valores de referencia del catálogo |
| D7 | Pesos del lead score; ¿se pregunta presupuesto o plazo? | **Decidido 2026-11-03 (ajustable):** plazo sí, presupuesto no; tamaño 25, rol 25, plazo 25, madurez 15, correo verificado 10, en `politicas/lead_score.yaml` |
| D8 | ¿Quién redacta y aprueba la política de datos? Además, validar lo marcado [VALIDAR LEGAL D8]: alcance de las dos finalidades, doble opt-in y qué se conserva tras una supresión, incluida la decisión provisional del 2026-11-05 sobre diagnósticos convertidos (organización sin plan: se borra; con plan: se conserva y se avisa) | Bloquea producción, no desarrollo |
| D9 | Metas del embudo y volumen esperado | Medir 4 semanas y fijar |
| D10 | La landing actual presenta el "Método JHERZ" como J-H-E-R-Z (J = Journey); ALIX lo describe como 5 fases "Del diagnóstico al valor". ¿Cuál se muestra y cómo se mapean? | **Decidido 2026-11-05 por Jacob:** J-H-E-R-Z con la fase de ALIX de cada letra. Significados de la landing actual: J Journey → fase 1, H Health Check → fase 2, E Engineering → fase 3, R Revolution → fase 4, Z Zero to Value → fase 5 |
