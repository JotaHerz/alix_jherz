# ADR-006 · Contenido de los documentos en Postgres, sin originales, y búsqueda léxica por defecto

**Estado:** aceptada por delegación de Jacob ("toma la decisión", 2026-11-08) · Spec: `specs/002-consola-consultor/spec.md` v0.1 (D5 y D6)

## Contexto
Verificado el 2026-11-08 en el código:
- La ingesta guarda tres archivos por documento en `ALIX_DIR_DATOS/<organizacion>/`: el original,
  el `.md` y la ficha. `leer_ficha` y `leer_seccion` los leen del disco.
  En Render, el disco de un web service **se borra en cada despliegue**. Un disco persistente cuesta
  aparte y quita los despliegues sin caída.
- La búsqueda usa embeddings locales (`sentence-transformers`, modelo `multilingual-e5-base`).
  El extra `embeddings` **no está en la imagen de Docker**, así que en staging `buscar_documentos` y la ingesta
  fallarían al importar. `sentence-transformers` arrastra PyTorch. La instancia actual tiene 512 MB y la
  API sola ya tiene un pico de 251 MB medido en la spec 001.
- ALIX ya lee primero la ficha y luego secciones por título (regla 6 de CLAUDE.md). La búsqueda es
  una de varias herramientas, no la única forma de llegar al contenido.

## Decisión
1. **El Markdown y la ficha se guardan en Postgres**, en columnas `markdown` y `ficha` de `documentos`.
   No quedan archivos en disco.
2. **No se conserva el archivo original.** Se convierte en un directorio temporal, se guarda su
   `sha256` para detectar duplicados y se descarta. Es mínimo dato (constitución, principio 4): lo que
   ALIX analiza es el Markdown, y si hace falta el original, la organización lo vuelve a cargar.
3. **La búsqueda por defecto es léxica, con el full-text de Postgres en español**: columna
   `tsvector` generada en `fragmentos` con índice GIN y orden por `ts_rank`. La semántica queda
   detrás de `ALIX_BUSQUEDA=semantica` para desarrollo local, y la ingesta solo calcula embeddings
   en ese modo.
4. Las evaluaciones (spec 002, HU-9) miden la cobertura con la búsqueda léxica. Si no alcanza el umbral
   que fije Jacob, se abre un ADR para embeddings externos con su análisis de Ley 1581, porque sería
   un nuevo encargado del tratamiento.

## Alternativas consideradas
- **Disco persistente en Render:** se paga aparte, impide despliegues sin caída y obliga a respaldar
  archivos además de la base. Conserva originales que nadie lee. Descartada.
- **Almacenamiento de objetos (S3, R2):** agrega un servicio, credenciales y otra ubicación de datos de
  clientes que habría que declarar. Desproporcionado para Markdown de pocos MB por organización. Descartada por ahora.
- **Embeddings locales en una instancia de 2 GB:** sube el costo fijo varias veces para una sola función,
  y el arranque se vuelve lento por cargar el modelo. Descartada mientras la búsqueda léxica no se demuestre insuficiente.
- **Embeddings por API (Voyage, OpenAI):** es barato y no usa memoria, pero envía el contenido de los clientes
  a un tercero más. Queda como plan B condicionado al punto 4.

## Consecuencias
- No hay archivos de clientes en disco. Borrar una organización es un `DELETE` en cascada, sin limpieza
  de archivos (REQ-10.1).
- La base crece con el Markdown. Con los topes de `politicas/carga.yaml`, en el peor caso (Empresarial: 30 archivos de
  250 000 tokens, unos 1 MB cada uno) una organización ocupa unos 30 MB más sus fragmentos. El disco de 1 GB alcanza
  para decenas de organizaciones así. Se vigila con el autoescalado activo.
- La búsqueda léxica no encuentra sinónimos ("despacho" frente a "entrega"). ALIX compensa leyendo la ficha y
  las secciones, y las evaluaciones dirán si basta.
- `ALIX_DIR_DATOS` deja de usarse en la ingesta. La regla 5 de CLAUDE.md (`datos/` fuera de git) se mantiene
  por los archivos locales de desarrollo.
- La columna `embedding` queda vacía en modo léxico. La migración no la borra, para conservar el modo semántico.
