# Spec 001 — Diagnóstico gratuito de madurez digital e IA en la landing de JHERZ.TECH

Estado: borrador para aprobación
Versión: 0.3 · Fecha: 2026-11-03 · Responsable: Jacob Henríquez (JHERZ.TECH)
Producto: puerta de entrada pública de **ALIX**. El diagnóstico gratuito es el estado
`previo_al_plan` de ALIX expuesto en la landing; el producto pagado es ALIX por plan
(Esencial, Profesional, Empresarial) acompañado por un consultor JHERZ.

## Cambios frente a la v0.1 (30-oct)

La v0.1 se escribió sin conocer el motor de ALIX. Esta versión la alinea con él. Nada
cambia en silencio: cada ajuste está aquí y en las decisiones D1–D9.

| # | v0.1 | v0.2 | Por qué |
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
- **Índice de madurez:** 0–100, `round((indice_global − 1) / 4 × 100)`.
- **Nivel:** `int(indice_global)` → nombre en `rubricas/madurez.yaml` (1 Inicial … 5 Optimizado). Equivale a tramos 0–24, 25–49, 50–74, 75–99, 100. [SUPUESTO D1b: aceptar estos tramos]
- **Ruta de criticidad:** ver `docs/proceso-carga-y-rutas.md` §1.
- **Caso de uso sugerido:** elemento de `metodologia/catalogo/casos_uso.yaml` (curado por JHERZ) con sector, rutas, nivel mínimo/máximo, valor, esfuerzo, adopción, riesgo y supuestos de ahorro.
- **Lead score:** 0–100 interno (`politicas/lead_score.yaml`). Nunca se muestra al prospecto.
- **Versión del motor:** tupla (encuesta, rúbrica, rutas, catálogo, lead score, código) registrada con cada diagnóstico.

## Historias de usuario y requisitos

### HU-1 (P1) Entender en segundos qué obtengo y cuánto tarda

- **REQ-1.1** La landing deberá presentar, en este orden: propuesta de valor; qué recibe el usuario (índice, rutas críticas, casos de uso con valor estimado, informe PDF); tiempo estimado; cómo funciona (3 pasos); resumen del método JHERZ [NECESITA ACLARACIÓN D10]; qué es ALIX; preguntas frecuentes (incluida "¿qué hacen con mis datos?"); llamado a iniciar.
- **REQ-1.2** El botón "Iniciar diagnóstico" deberá ser visible sin desplazamiento en 360×640 y 1366×768.
- **REQ-1.3** Todas las pantallas deberán mostrar un enlace a la política de tratamiento de datos.

### HU-2 (P1) Responder un cuestionario corto y relevante

- **REQ-2.1** CUANDO el visitante inicia, el sistema deberá pedir primero sector (lista cerrada con "Otro"), tamaño (rangos de `ctx_tamano`) y rol del respondiente.
- **REQ-2.2** El sistema deberá presentar las preguntas agrupadas por sección de la encuesta, con opciones cerradas, indicando el progreso (sección x de n y %). Total entre 20 y 25 preguntas.
- **REQ-2.3** CUANDO el visitante selecciona su sector, el sistema deberá usarlo para elegir los casos de uso. Las preguntas de madurez son comunes a todos los sectores.
- **REQ-2.4** El sistema deberá incluir una pregunta de selección múltiple (0 a 3 opciones) sobre los procesos que más tiempo consumen o más errores generan; cada opción declara las rutas que eleva.
- **REQ-2.5** El sistema deberá permitir volver a la pregunta anterior sin perder respuestas.
- **REQ-2.6** SI el visitante intenta avanzar sin responder una pregunta obligatoria, ENTONCES el sistema deberá indicarlo junto a la pregunta y no avanzar.
- **REQ-2.7** MIENTRAS el cuestionario esté en curso en el mismo navegador, el sistema deberá conservar las respuestas al recargar (almacenamiento local, sin datos personales, borrado al registrarse).
- **REQ-2.8** El sistema deberá generar el formulario a partir de la encuesta servida por la API, sin preguntas escritas en el frontend.

### HU-3 (P1) Registrarme sabiendo para qué se usan mis datos

- **REQ-3.1** CUANDO el visitante responde la última pregunta, el sistema deberá pedir: nombre, correo, organización, cargo, ciudad y teléfono (opcional).
- **REQ-3.2** El sistema deberá pedir autorización expresa (Ley 1581 de 2012) con casilla no premarcada, finalidad (envío del informe y contacto comercial sobre el diagnóstico) y enlace a la política.
- **REQ-3.3** SI no hay autorización, ENTONCES el sistema deberá impedir el registro y explicar que es necesaria para enviar el informe.
- **REQ-3.4** CUANDO el registro se completa, el sistema deberá guardar evidencia: fecha y hora UTC, versión de la política, texto exacto mostrado y finalidades aceptadas.
- **REQ-3.5** El sistema deberá ofrecer una casilla separada y opcional para recibir contenido futuro.
- **REQ-3.6** SI el correo no tiene formato válido, ENTONCES el sistema deberá mostrar el error junto al campo (validado también en el servidor).
- **REQ-3.7** El sistema deberá rechazar envíos automatizados sin pasos visibles para usuarios legítimos (verificación invisible + campo trampa + límite por IP), con desafío visible solo ante tráfico sospechoso.
- **REQ-3.8** Las respuestas viajan al servidor solo en el registro; el servidor recalcula todo (el resultado nunca se acepta desde el cliente).

### HU-4 (P1) Ver un resumen inmediato

- **REQ-4.1** CUANDO el registro se completa, el sistema deberá mostrar índice, nivel, radar por dimensión, las 3 rutas críticas (solo nombre y nivel) y el aviso de que el informe fue enviado.
- **REQ-4.2** La pantalla de resultado deberá mostrar el llamado "Agendar sesión de devolución".
- [SUPUESTO] Casos de uso, matriz y valor solo van en el informe.

### HU-5 (P1) Recibir un informe útil

- **REQ-5.1** CUANDO el registro se completa, el sistema deberá generar un PDF con la marca JHERZ.TECH y enviarlo al correo con: (a) índice, nivel y radar; (b) fortalezas (2 dimensiones más altas) y brechas por dimensión; (c) 3 bloqueantes = 3 rutas más críticas con su explicación; (d) 3 a 5 casos de uso; (e) matriz impacto/esfuerzo de esos casos; (f) valor estimado; (g) checklist de riesgos (datos personales, uso no controlado de IA, proveedores, supervisión humana); (h) hoja de ruta 30-60-90 genérica según nivel; (i) llamado a agendar.
- **REQ-5.2** El valor de cada caso deberá calcularse como `horas_ahorradas_mes = horas_tarea_mes × porcentaje_ahorro` y `valor_mes = horas_ahorradas_mes × costo_hora`, con valores de referencia del catálogo por tamaño de organización, mostrando fórmula y supuestos. [SUPUESTO D6: no se piden al usuario]
- **REQ-5.3** Toda estimación deberá rotularse "orientativa" y no presentarse como promesa.
- **REQ-5.4** SI el envío falla, ENTONCES el sistema deberá reintentar al menos 3 veces con espera creciente; si persiste, marcar el diagnóstico como `informe_no_entregado` y notificar al administrador.
- **REQ-5.5** Mismas respuestas + misma versión del motor ⇒ mismo índice, nivel, rutas, casos de uso y valores.
- **REQ-5.6** Cada diagnóstico deberá registrar la versión del motor (ver Definiciones).
- **REQ-5.7** El PDF no se almacena: se regenera desde el diagnóstico guardado cuando se necesite.

### HU-6 (P1) Agendar la sesión fácilmente

- **REQ-6.1** El sistema deberá ofrecer el agendamiento desde la pantalla de resultado y desde el correo, con disponibilidad real del calendario de JHERZ y el diagnóstico prellenado.
- **REQ-6.2** CUANDO el prospecto agenda, el sistema deberá asociar la cita al diagnóstico y mostrarla al administrador.
- **REQ-6.3** SI el prospecto no agenda en 3 días y autorizó contacto comercial, ENTONCES el sistema deberá enviar un único recordatorio.

### HU-7 (P2) Ver los leads calificados

- **REQ-7.1** CUANDO un prospecto se registra, el sistema deberá calcular el lead score con tamaño, rol, plazo declarado y nivel de madurez, con pesos en `politicas/lead_score.yaml`. [SUPUESTO D7]
- **REQ-7.2** CUANDO un prospecto se registra, el sistema deberá notificar al administrador con nombre, organización, sector, índice, lead score, plan de ALIX recomendado y estado de agenda.
- **REQ-7.3** El administrador deberá poder listar diagnósticos con filtros por sector, nivel, lead score y estado (registrado, informe entregado, informe no entregado, sesión agendada).
- **REQ-7.4** Solo el administrador autenticado deberá acceder a datos de leads.

### HU-8 (P2) Ejercer mis derechos como titular

- **REQ-8.1** El sistema deberá ofrecer un canal para consulta, actualización o supresión, indicado en la política y en cada correo.
- **REQ-8.2** CUANDO el administrador aprueba una supresión, el sistema deberá borrar los datos personales del titular y conservar solo respuestas anonimizadas, si la política lo declara.

### HU-9 (P2) Medir el embudo

- **REQ-9.1** El sistema deberá registrar, sin datos personales: visita, inicio, abandono por sección, registro completado, informe entregado, clic en agendar, sesión agendada.
- **REQ-9.2** El sistema deberá funcionar sin cookies de analítica; solo usa un identificador aleatorio de sesión en `sessionStorage`.

### HU-10 (P2) Convertir un lead en cliente de ALIX

- **REQ-10.1** CUANDO el administrador convierte un diagnóstico, el sistema deberá crear la organización en ALIX (sin plan), copiar sus respuestas de encuesta y dejar disponible la recomendación de plan, sin pedir de nuevo la encuesta.
- **REQ-10.2** El sistema deberá registrar quién convirtió y desde qué diagnóstico.

## No funcionales (atributos de calidad)

| Atributo | Escenario medible | Cómo se verifica |
|---|---|---|
| Conversión/usabilidad | Cuestionario ≤ 10 min; usable desde 360 px; español neutro | Prueba con 3 personas cronometrada; Playwright en viewport 360 |
| Privacidad | Cifrado en tránsito y reposo; sin datos personales en logs ni eventos; secretos fuera del código; Ley 1581 | Revisión del subagente `revisor-datos-personales`; test que inspecciona logs |
| Rendimiento | LCP < 2,5 s en móvil 4G; resultado < 3 s tras registro; informe < 5 min p95 | Lighthouse (perfil móvil); test de tiempo del endpoint; métrica `enviado − creado` |
| Mantenibilidad del modelo | Preguntas, pesos, umbrales, catálogo y lead score son YAML versionado | Tests de referencia: mínimo, máximo, mixto, sector "Otro" |
| Costo | ≤ [NECESITA ACLARACIÓN D3] USD/mes para ≤ [D9] diagnósticos/mes | Tabla de costos en ADR-004 |

## Casos límite

- Mismo correo varias veces: nuevo diagnóstico ligado al mismo prospecto; se envía el más reciente.
- Todo en 1: índice 0, Inicial, casos de habilitación (procesos, datos), no IA avanzada.
- Todo en 5: índice 100, Optimizado, casos de escalamiento.
- Sector "Otro": casos transversales.
- Ningún proceso seleccionado: casos por sector, rutas y nivel.
- Empate de casos: menor esfuerzo, luego mayor valor, luego `id` alfabético.
- Abandono a mitad: no se guarda nada personal; solo el evento de abandono.
- Correo rebotado: `informe_no_entregado` (REQ-5.4).
- Doble clic en enviar: clave de idempotencia ⇒ un diagnóstico y un correo.
- Respuesta fuera de escala u opción inexistente: 422 con el campo.
- Texto libre opcional > 280 caracteres: se rechaza.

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

| ID | Pregunta | Por defecto si no se decide |
|---|---|---|
| D1 | ¿Agregar la dimensión "IA y gobierno de datos" (3 preguntas) al método? | **Decidido 2026-11-03: sí.** Hecho en encuesta v2, rúbrica v2 y ruta `ia_gobierno` |
| D1b | ¿Tramos de nivel 0–24/25–49/50–74/75–99/100? | Sí |
| D2 | ¿Ya existe la landing de JHERZ.TECH? ¿En qué plataforma? | **Decidido 2026-11-03:** existe en Render, DNS en Google. Se reemplaza por la landing Astro en el mismo servicio de Render. Falta: acceso al repositorio actual |
| D3 | Presupuesto mensual y hosting del backend | Render (Docker) + Supabase plan pago en `sa-east-1` |
| D4 | Remitente y dominio | `diagnostico@jherz.tech` vía Resend |
| D5 | Herramienta de agenda y duración | Cal.com, sesión de 30 min |
| D6 | Calculadora: ¿el usuario ingresa horas y costos? | No: valores de referencia del catálogo |
| D7 | Pesos del lead score; ¿se pregunta presupuesto o plazo? | Plazo sí, presupuesto no; pesos en `politicas/lead_score.yaml` |
| D8 | ¿Quién redacta y aprueba la política de datos? | Bloquea producción, no desarrollo |
| D9 | Metas del embudo y volumen esperado | Medir 4 semanas y fijar |
| D10 | La landing actual presenta el "Método JHERZ" como J-H-E-R-Z (J = Journey); ALIX lo describe como 5 fases "Del diagnóstico al valor". ¿Cuál se muestra y cómo se mapean? | Mostrar J-H-E-R-Z con la fase de ALIX que corresponde a cada letra, una vez que Jacob confirme el significado de H, E, R y Z |
