# Spec 002 — Consola de ALIX para el consultor JHERZ (fases 1 y 2)

Estado: aprobada por Jacob el 2026-11-08 (D1–D6 siguen abiertas con su valor por defecto)
Versión: 0.1 · Fecha: 2026-11-08 · Responsable: Jacob Henríquez (JHERZ.TECH)
Producto: primera pantalla de trabajo de **ALIX**. La spec 001 trae al prospecto y lo convierte en
organización. Esta spec permite que un consultor JHERZ trabaje con ALIX sobre esa organización
durante las fases 1 (Análisis del negocio) y 2 (Diagnóstico de madurez).

## Cambios de versión

| # | Antes | Ahora | Por qué |
|---|---|---|---|
| — | — | Versión inicial | Respuestas de Jacob del 2026-11-08: solo consultores, fases 1 y 2, primero con datos ficticios |

## Contexto y objetivo

El motor de ALIX ya existe, pero hoy solo se puede usar llamando a la API: conversación con
herramientas, máquina de fases, encuesta, plan documental, ingesta y presupuesto de tokens.
Esa API no tiene autenticación y está apagada en producción (spec 001, C8 y C21). Jacob no tiene
una pantalla donde ver a ALIX trabajar, y el método no se ha probado de punta a punta en ninguna
organización (etapa 1 de la hoja de ruta).

**Objetivo:** que un consultor JHERZ, con su sesión, lleve una organización de prueba desde la
encuesta hasta el cierre aprobado de la fase 2. Debe conversar con ALIX, cargar documentos, ver los
entregables con su fuente y aprobar cada cierre. Además, debe poder medir la calidad de ALIX con
casos ficticios antes de usarlo con un cliente real.

**Indicador de éxito:** las 3 organizaciones ficticias de evaluación completan las fases 1 y 2
en la consola. Cada hallazgo y cada brecha cita una fuente existente, y Jacob califica el resultado
como útil para una sesión real.
[NECESITA ACLARACIÓN: el criterio de "útil" lo define Jacob al revisar el primer caso.]

## Actores

- **Consultor JHERZ**: hoy solo Jacob. Usa la consola, conversa con ALIX y aprueba los cierres de fase.
- **ALIX**: propone, registra entregables con su fuente y pide lo que falta. No aprueba nada.
- **Organización**: es el objeto de trabajo. En esta iteración no entra a la consola.

## Definiciones

- **Organización de prueba**: organización ficticia o de piloto, marcada así al crearla. Es la
  única con la que se pueden cargar documentos y conversar mientras D2 siga abierta.
- **Organización de cliente**: viene de convertir un lead (spec 001, HU-10) o se crea como real.
- **Entregable**: registro de una fase (hallazgo, objetivo de negocio, brecha, encuesta completa)
  con título, contenido y fuente.
- **Fuente**: documento y fragmento, respuesta de encuesta o dato aportado por el consultor en la
  conversación (regla 4 de CLAUDE.md).
- **Requerimiento**: pregunta que ALIX deja abierta porque le falta información. Su estado es
  abierto, resuelto o supuesto, y puede ser crítico.
- **Turno**: un mensaje del consultor y todo lo que ALIX hace hasta responder, incluidas las
  llamadas a herramientas.

## Historias de usuario y requisitos

### HU-1 (P1) Entrar con mi sesión de consultor
- **REQ-1.1** SI una petición a la consola no trae una sesión de consultor válida, ENTONCES el
  sistema deberá rechazarla sin revelar si la organización existe.
- **REQ-1.2** El sistema deberá exponer la consola en producción solo detrás de esa sesión. Ninguna
  ruta de la consola responderá sin autenticación (constitución, principio 6; ver D1).
- **REQ-1.3** CUANDO el consultor aprueba, crea o elimina algo, el sistema deberá registrar quién
  lo hizo con la identidad de la sesión, no con un texto escrito por el cliente HTTP.

### HU-2 (P1) Ver mis organizaciones y en qué punto está cada una
- **REQ-2.1** CUANDO el consultor abre la consola, el sistema deberá listar las organizaciones con
  nombre, tipo (prueba o cliente), plan, fase actual, estado de la encuesta, documentos cargados
  sobre el cupo y consumo de tokens del mes sobre el tope.
- **REQ-2.2** CUANDO el consultor abre una organización, el sistema deberá mostrar la fase actual,
  los entregables mínimos que faltan y los requerimientos abiertos, con los críticos marcados.

### HU-3 (P1) Preparar una organización: encuesta y plan
- **REQ-3.1** CUANDO el consultor crea una organización, el sistema deberá pedir nombre, sector y
  tipo. La organización nace sin plan (regla 7 de CLAUDE.md).
- **REQ-3.2** CUANDO el consultor abre una organización convertida desde un lead, el sistema deberá
  mostrar la encuesta ya copiada y no pedirla de nuevo.
- **REQ-3.3** El sistema deberá permitir responder o completar la encuesta de madurez desde la consola.
  Mostrará las preguntas pendientes y, al completarla, el puntaje por dimensión y la recomendación
  de plan.
- **REQ-3.4** SI la encuesta no está completa, ENTONCES el sistema no deberá permitir elegir plan
  ni cargar documentos, y deberá indicar qué falta.
- **REQ-3.5** CUANDO el consultor elige el plan, el sistema deberá mostrar el plan documental: las
  solicitudes de documento por ruta de criticidad, con sus cupos.

### HU-4 (P1) Cargar los documentos que pide el plan
- **REQ-4.1** CUANDO el consultor carga un archivo, el sistema deberá asociarlo a una solicitud del
  plan documental o a "general", y mostrar el resultado: convertido, con número de secciones y
  fragmentos, o rechazado, con el motivo en lenguaje claro (formato, tamaño, cupo del plan o duplicado).
- **REQ-4.2** El sistema deberá aplicar los topes del plan de la organización. Nunca usará cifras fijas
  en el código (regla 8 de CLAUDE.md).
- **REQ-4.3** MIENTRAS una carga se procesa, el sistema deberá mostrar que está en curso. El consultor
  podrá seguir usando el resto de la consola.
- **REQ-4.4** SI la organización es de tipo cliente y D2 no está resuelta, ENTONCES el sistema deberá
  rechazar la carga y explicar por qué.

### HU-5 (P1) Conversar con ALIX sobre la organización
- **REQ-5.1** CUANDO el consultor envía un mensaje, el sistema deberá responder con el texto de ALIX
  y la lista de acciones del turno: herramienta usada, qué registró y qué pidió.
- **REQ-5.2** MIENTRAS ALIX trabaja en un turno, el sistema deberá mostrar progreso y no aceptar otro
  mensaje para la misma organización hasta terminar.
- **REQ-5.3** CUANDO el consultor vuelve a abrir una organización, el sistema deberá mostrar el
  historial de la conversación en orden.
- **REQ-5.4** El sistema deberá construir el historial que se envía a Claude sin separar un uso de
  herramienta de su resultado. Hoy el corte por número de mensajes puede romper ese par (plan 001,
  riesgo alto).
- **REQ-5.5** SI la organización alcanzó su presupuesto mensual de tokens, ENTONCES el sistema deberá
  decirlo sin llamar a Claude y mostrar el consumo.
- **REQ-5.6** SI Claude no responde o devuelve error, ENTONCES el sistema deberá mostrar un mensaje
  claro, conservar el mensaje del consultor para reintentar y no guardar un turno a medias.
- **REQ-5.7** SI la organización es de tipo cliente y D2 no está resuelta, ENTONCES el sistema no
  deberá enviar sus datos a Claude.

### HU-6 (P1) Revisar los entregables y su fuente
- **REQ-6.1** El sistema deberá mostrar los entregables de las fases 1 y 2 agrupados por fase y
  tipo, cada uno con su fuente. Si la fuente es un documento, mostrará el fragmento citado.
- **REQ-6.2** SI un entregable cita un documento o fragmento que no existe en la organización,
  ENTONCES el sistema deberá marcarlo como "fuente no verificable", y ese entregable no contará
  para el cierre de fase.
- **REQ-6.3** El sistema deberá permitir al consultor resolver un requerimiento (con su respuesta) o
  aceptarlo como supuesto, registrando quién y cuándo.
- **REQ-6.4** El sistema deberá mostrar el perfil de madurez de la fase 2: nivel actual por dimensión
  y las brechas registradas.

### HU-7 (P1) Aprobar el cierre de fase
- **REQ-7.1** CUANDO la fase actual cumple sus entregables mínimos y no tiene requerimientos críticos
  abiertos, el sistema deberá habilitar "Aprobar cierre" (criterios de avance de la fase 1).
- **REQ-7.2** CUANDO el consultor aprueba, el sistema deberá pedir confirmación y un comentario
  opcional, guardar la aprobación con la identidad de la sesión y avanzar a la fase siguiente.
- **REQ-7.3** SI faltan entregables o hay requerimientos críticos abiertos, ENTONCES el sistema
  deberá mostrar exactamente qué falta y no aprobar.
- **REQ-7.4** El sistema no deberá permitir que ALIX apruebe una fase. ALIX solo puede solicitar
  el cierre (constitución, principio 3).

### HU-8 (P2) Controlar el costo
- **REQ-8.1** El sistema deberá mostrar el consumo de tokens del mes por organización, con su costo
  estimado en USD según la tarifa vigente del modelo configurado.
- **REQ-8.2** CUANDO una organización supera el 80 % de su tope mensual, el sistema deberá avisarlo
  en la consola.

### HU-9 (P2) Medir la calidad de ALIX con casos ficticios
- **REQ-9.1** El sistema deberá contar con 3 casos de evaluación de organizaciones ficticias de
  sectores distintos, con documentos, encuesta y resultado esperado para las fases 1 y 2.
- **REQ-9.2** CUANDO se corren las evaluaciones, el sistema deberá informar por caso: fidelidad (% de
  entregables con fuente existente), cobertura (% de hallazgos y brechas esperados encontrados) y
  método (requerimientos pedidos en vez de datos inventados). También informará los tokens y el
  costo de la corrida.
- **REQ-9.3** Las evaluaciones deberán correr contra una base temporal y nunca contra datos de clientes.

### HU-10 (P2) Eliminar una organización de prueba
- **REQ-10.1** CUANDO el consultor elimina una organización de prueba, el sistema deberá pedir
  confirmación escribiendo su nombre y borrar todo lo asociado: documentos originales, Markdown,
  fragmentos, tablas, mensajes y entregables.
- **REQ-10.2** El sistema no deberá ofrecer eliminar organizaciones de cliente desde la consola en
  esta iteración. La supresión de un cliente sigue el flujo de derechos de la spec 001.

## No funcionales (atributos de calidad)

| Atributo | Medida | Cómo se verifica |
|---|---|---|
| Aislamiento | 0 filas de otra organización en cualquier respuesta de la consola | Pruebas con 2 organizaciones y búsquedas cruzadas, también en el índice vectorial |
| Seguridad | 100 % de rutas de consola con 401/redirección sin sesión; protección CSRF en toda acción que cambia estado | Prueba que recorre todas las rutas montadas |
| Trazabilidad | 100 % de entregables con fuente; 100 % de aprobaciones con identidad de sesión | Pruebas y evaluaciones (REQ-9.2) |
| Tiempo | Primera señal de progreso de un turno en ≤ 2 s; turno completo p95 ≤ 60 s [SUPUESTO] | Medición en staging con los casos de evaluación |
| Memoria | El servicio cabe en la instancia elegida con ingesta y embeddings activos [NECESITA ACLARACIÓN: hoy el pico es 251 MB de 512 MB sin el modelo de embeddings] | Medición en staging cargando un PDF y un Excel |
| Costo | Costo de API por organización en fases 1 y 2 conocido y bajo el presupuesto de D4 | Reporte de REQ-9.2 |
| Accesibilidad | Sin violaciones serias de axe en las pantallas de la consola | Prueba automática como en T19 de la spec 001 |
| Datos personales | Ningún contenido de mensajes ni documentos en logs | Revisión con el revisor de datos personales y prueba de logs |

## Casos límite

- Dos pestañas envían mensajes a la misma organización al mismo tiempo: se procesa uno y el otro
  recibe "ALIX está respondiendo".
- ALIX agota el número máximo de pasos con herramientas: el turno se guarda completo y la respuesta
  lo dice; el historial queda válido para el siguiente turno.
- El historial supera el límite de mensajes justo después de un uso de herramienta (REQ-5.4).
- Se carga el mismo archivo dos veces: se rechaza por duplicado con el nombre del documento existente.
- Se cambia el plan a uno menor con más documentos cargados que el nuevo cupo: no se borra nada,
  se bloquean nuevas cargas y se avisa.
- Se repite la encuesta con la fase 2 ya aprobada: se recalculan puntajes y rutas, pero la aprobación
  no se revierte [SUPUESTO].
- La sesión expira a mitad de un turno: el turno termina y se guarda; la siguiente acción pide
  entrar de nuevo.
- Un documento escaneado sin texto: se rechaza o se marca "sin texto extraíble"; no cuenta como fuente.
- Organización convertida de un lead cuyo titular pidió la supresión después: se aplica la regla
  provisional de la spec 001 (T14, [VALIDAR LEGAL D8]).

## Fuera de alcance (esta iteración)

Acceso de clientes y portal del cliente; varios consultores con cuentas y roles propios (ver D3);
fases 3 a 5 (portafolio, matriz, planes de trabajo, KPIs y tablero de valor); exportar entregables
con la marca en Word o PDF; uso con documentos reales de clientes mientras D2 siga abierta;
notificaciones por correo; idiomas distintos al español.

## Criterios de finalización

1. Los 3 casos de evaluación completan las fases 1 y 2 en la consola, con el reporte de REQ-9.2.
2. Todas las pruebas de aislamiento, sesión y transición de fases en verde, con su salida registrada.
3. La consola funciona en staging detrás de la sesión, y el resto de la superficie de producción no cambia.
4. El revisor de código y el de datos personales no dejan hallazgos altos abiertos.
5. Jacob recorre un caso completo y aprueba la experiencia.

## Decisiones abiertas (con valor por defecto)

| # | Pregunta | Valor por defecto | Quién decide |
|---|---|---|---|
| D1 | ¿Dónde vive la consola en producción? | Bajo `/admin`, con la sesión actual: la constitución (principio 6) no cambia | Jacob |
| D2 | ¿Qué se necesita para usar ALIX con datos reales de clientes? Documentos y respuestas se envían a la API de Anthropic, lo que implica una transferencia internacional (Ley 1581) | Bloqueado para organizaciones de cliente hasta tener acuerdo de tratamiento con el cliente, aviso de transferencia, plazo de retención y almacenamiento privado de originales. Se valida con revisión legal (junto con D8 de la spec 001) | Jacob y asesor legal |
| D3 | ¿Una sola cuenta de consultor o cuentas individuales? | Una sola, la de `/admin`. La identidad registrada es el nombre configurado del consultor. Cuentas por consultor en otra feature | Jacob |
| D4 | Presupuesto mensual de API de Claude para pruebas y evaluaciones | [NECESITA ACLARACIÓN] Sin cifra no hay alerta global, solo la del tope por organización | Jacob |
| D5 | ¿Dónde se guardan los archivos originales y el Markdown en Render? El disco del servicio se borra en cada despliegue | Disco persistente de Render o almacenamiento de objetos. Se decide en el plan con su costo, y la consola no se publica en staging sin resolverlo | Jacob, con propuesta en el plan |
| D6 | ¿Embeddings locales o servicio externo? El modelo local puede no caber en la instancia | Se mide en el plan. Si no cabe, se propone un servicio externo con su ADR (constitución, principio 8) | Jacob, con propuesta en el plan |
