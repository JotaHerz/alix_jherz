# Proceso de arranque: encuesta → rutas de criticidad → documentos en Markdown

Objetivo: que ALIX pida **solo los documentos que importan**, en el orden que
importa, y que los analice con un **consumo de tokens controlado**.

```
 0. Organización creada SIN plan
        │
 1. Encuesta de madurez       2. Rutas de criticidad       2b. Recomendación      3. Plan documental
 ┌──────────────────┐         ┌──────────────────────┐     ┌────────────────┐     ┌──────────────────────┐
 │ 17 escala        │ ──────► │ brecha×peso×relevan. │ ──► │ plan sugerido  │ ──► │ base (2) + cupos del │
 │ 7 de contexto    │         │ crítica…baja → orden │     │ + cobertura de │     │ plan ELEGIDO         │
 └──────────────────┘         └──────────────────────┘     │ cada plan      │     │ ≤ max_archivos_total │
                                                           └───────┬────────┘     └──────────┬───────────┘
                                                    la organización│elige el plan            │ el cliente carga
                                                                   └────────────────────────►▼
 6. Análisis con presupuesto     5. Indexación                       4. Control de carga y conversión
 ┌────────────────────┐          ┌───────────────────────────┐       ┌──────────────────────────┐
 │ ALIX lee la ficha  │ ◄─────── │ fragmentos del .md por    │ ◄──── │ formato, tamaño, páginas │
 │ (≤1.500 tokens) y  │          │ sección + embeddings      │       │ cupo, duplicados         │
 │ busca fragmentos   │          │ filas de Excel → SQL      │       │ → .md con frontmatter    │
 │ (≤6.000 por búsq.) │          └───────────────────────────┘       │ → ficha .md              │
 └────────────────────┘                                              └──────────────────────────┘
```

## 1. La encuesta define la ruta
Con el puntaje de cada dimensión (`encuesta/madurez_digital.yaml`) se calcula:

`criticidad = (5 − puntaje)/4 × peso × relevancia × 100` (tope 100)

- **Brecha:** puntaje 1 → 1,0; puntaje 5 → 0.
- **Relevancia 1,5** si una opción elegida en `ctx_objetivo` o `ctx_dolores` declara la
  ruta (`rutas:` en la encuesta), o si el texto libre de `ctx_dolor`, que solo existe en la consola,
  menciona palabras clave de la ruta (`metodologia/rutas.yaml`). Así un dolor
  como "los pedidos se digitan a mano" eleva la ruta de procesos. Sector, tamaño, rol y
  plazo no influyen.
- **Niveles:** crítica ≥ 75 · alta ≥ 50 · media ≥ 25 · baja < 25.
  Ejemplo: puntaje 2 → 75 (crítica); puntaje 3 → 50 (alta), pero 75 (crítica)
  si la ruta es relevante; puntaje 4 → 25 (media).

Las rutas ordenadas por criticidad son la **ruta de trabajo**: ALIX profundiza
primero en las críticas, y las propuestas de valor de la fase 3 salen de ellas.

## 2. El plan se elige después de la encuesta
La organización se crea **sin plan**. Mientras no lo elige rige `previo_al_plan`:
no se cargan documentos y ALIX solo explica el resultado de la encuesta y la
recomendación, con un presupuesto pequeño de conversación (300 mil tokens).

**Recomendación** (`GET /organizaciones/{id}/recomendacion-plan`):
1. Documentos necesarios = 2 base + el imprescindible (prioridad 1) de cada ruta crítica o alta.
2. Para cada plan se simula su plan documental y se mide qué % de lo necesario cubre.
3. Se recomienda el plan más pequeño que cubra ≥ 80 %, sin bajar del mínimo por
   tamaño de la organización (51-200 personas → Profesional; más de 1000 → Empresarial).
4. Se muestran todas las opciones con su cobertura y las rutas que quedarían sin
   documentos, para que la organización decida informada.

| Escenario (pruebas) | Recomendado | Cobertura Esencial / Profesional / Empresarial |
|---|---|---|
| Madurez alta (todo en 4), 11-50 personas | Esencial | 100 / 100 / 100 % |
| 2 rutas críticas, resto maduro, 11-50 | Esencial | 100 / 100 / 100 % |
| Madurez baja (todo en 1–3), 11-50 | Profesional | 57 / 100 / 100 % |
| Distribuidora del caso de prueba, 51-200 | Profesional | 57 / 100 / 100 % |
| Cualquier madurez, más de 1000 personas | Empresarial | por tamaño |

**Elección** (`PUT /organizaciones/{id}/plan`): solo con la encuesta completa. Genera
el plan documental con los cupos del plan elegido y registra quién eligió, el plan
recomendado y el anterior. Se puede cambiar después (por ejemplo, subir de plan):
se recalculan las solicitudes pendientes y se conservan las recibidas.

## 2b. Planes comerciales
Los topes salen de `politicas/carga.yaml` (sección `comun` + la del plan) y se
pueden cambiar sin tocar código.

| Tope | Esencial | Profesional | Empresarial |
|---|---|---|---|
| Documentos por organización | 8 | 15 | 30 |
| Documentos sin solicitud | 2 | 3 | 5 |
| Tamaño por archivo | 10 MB | 20 MB | 50 MB |
| Páginas por PDF | 60 | 150 | 400 |
| Tokens por documento (.md) | 60.000 | 120.000 | 250.000 |
| Tokens por búsqueda | 4.000 | 6.000 | 8.000 |
| Tokens de conversación al mes | 2 M | 6 M | 15 M |
| Cupo por ruta crítica / alta / media / baja | 2 / 1 / 0 / 0 | 4 / 3 / 1 / 0 | 6 / 4 / 2 / 1 |
| Formatos | PDF, Excel, CSV, Word, TXT | + PowerPoint, HTML | + EPUB, JSON, XML, Outlook |

- El consumo real de tokens se registra en cada llamada a Claude (`consumo_tokens`)
  y ALIX se detiene al llegar al tope mensual del plan (`GET /organizaciones/{id}/consumo`).
- Las cifras son una propuesta inicial: JHERZ debe ajustarlas a sus precios y costos.

## 3. Plan documental con tope
- Siempre se piden 2 documentos base (presentación/plan estratégico y organigrama).
- Cada ruta tiene un cupo máximo según su nivel y el plan (tabla anterior).
- El reparto va **por rondas de prioridad**: primero el documento imprescindible de
  cada ruta (de la más a la menos crítica), luego los de prioridad 2, y así, hasta
  llenar el tope del plan. Ninguna ruta crítica se queda sin su documento clave
  porque otra acaparó el cupo con complementarios.
- Cada solicitud queda registrada con **para qué** se necesita, para que el
  cliente entienda por qué se le pide.

## 4. Control de carga
Antes de procesar un archivo se valida, según el plan: formato permitido, tamaño, páginas de
PDF, tope total de archivos, tope de archivos sin solicitud y duplicados por hash.
El mensaje de rechazo dice qué hacer (por ejemplo, "divide el PDF o carga solo
las páginas del procedimiento").

## 5. Conversión a Markdown (híbrida)
Todo archivo se convierte a un `.md` normalizado en `datos/<org>/md/`. Se usa
MarkItDown donde rinde mejor y el conversor propio donde ahorra más tokens
(comparación en `decisiones/ADR-002-markitdown.md`):

| Origen | Conversor | Cómo queda en el .md | Qué NO entra al .md |
|---|---|---|---|
| PDF | ALIX | `## Pág. N` por página; encabezados y pies repetidos solo en su 1.ª aparición | — |
| Excel/CSV | ALIX | por hoja: perfil de columnas (tipo, vacíos, mín/máx/promedio, valores frecuentes) + muestra de 15 filas | las filas completas: van a `datos_tabulares` para cálculos con SQL |
| Word, HTML, EPUB, JSON, XML, Outlook | MarkItDown | títulos normalizados a `##`, tablas en Markdown | imágenes sin descripción, comentarios HTML |
| PowerPoint | MarkItDown | `## Diapositiva N` con su título y texto | — |
| TXT/MD | ALIX | tal cual, títulos normalizados | — |

Cada `.md` lleva un encabezado YAML con documento, ruta, solicitud, páginas u
hojas, **tokens estimados** y hash. Si supera `max_tokens_documento` se rechaza.

Además se genera una **ficha** (`*.ficha.md`, ≤ 1.500 tokens): metadatos,
estructura (secciones) y un extracto inicial. Es lo primero que lee ALIX.

## 6. Análisis con presupuesto
- `leer_ficha` → visión general del documento, barato.
- `buscar_documentos` → fragmentos relevantes hasta `max_tokens_por_busqueda`.
- `leer_seccion` → una sección puntual del .md, hasta `max_tokens_por_lectura`.
- Los números se calculan sobre `datos_tabulares`, no leyendo filas en el chat.

Cada documento registra sus tokens estimados, de modo que el consultor ve cuánto
"pesa" el contexto de cada empresa.

## 7. Afinar las propuestas de valor
Con cada documento recibido en una ruta, ALIX revisa sus hallazgos y brechas de
esa ruta, y ajusta valor, esfuerzo y adopción de las iniciativas relacionadas.
Si detecta un vacío, puede pedir un documento adicional (`pedir_documento`)
solo si queda cupo.
