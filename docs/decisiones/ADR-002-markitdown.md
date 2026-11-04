# ADR-002 · Conversión híbrida a Markdown con MarkItDown

**Estado:** aceptada · 2026-11-03

## Contexto
ALIX convierte todo documento a Markdown antes de analizarlo, para controlar tokens.
Se evaluó [MarkItDown](https://github.com/microsoft/markitdown) (Microsoft, licencia MIT,
versión 0.1.7) frente al conversor propio, con cuatro archivos de prueba.

## Resultados (tokens estimados)

| Archivo | MarkItDown | Conversor ALIX | Observación |
|---|---|---|---|
| Excel, 1.200 filas | 21.601 | 461 | MarkItDown vuelca todas las filas; ALIX genera perfil de columnas + 15 filas de muestra y deja las filas en SQL |
| PDF, 12 páginas | 5.876 | 5.449 | MarkItDown repite encabezado y pie en cada página y no marca páginas; ALIX marca `## Pág. N` (para citar) y deja encabezado/pie una sola vez |
| Word | 1.045 | — | ALIX no lo leía; MarkItDown conserva títulos y tablas |
| PowerPoint | 286 | — | ALIX no lo leía; MarkItDown separa por diapositiva |

Ninguno de los dos conserva bien las tablas de un PDF; para PDF complejos o escaneados
MarkItDown ofrece Azure Document Intelligence (servicio pago), que se puede evaluar después.

## Decisión
Conversión **híbrida**:
- **MarkItDown** para Word, PowerPoint, HTML, EPUB, JSON, XML y correos de Outlook.
  Su salida se normaliza a la convención de ALIX (secciones `## `, diapositivas como
  `## Diapositiva N`, sin comentarios HTML ni imágenes vacías).
- **Conversor propio** para Excel/CSV (perfil tabular) y PDF (páginas marcadas,
  encabezados y pies repetidos se dejan una sola vez).
- Sobre cualquier conversión se aplican los mismos topes: tokens por documento, ficha,
  y presupuesto por búsqueda, según el plan de la organización.

## Consecuencias
- Nuevo extra opcional: `pip install -e ".[conversores]"`.
- Los planes deciden qué formatos se aceptan (`politicas/carga.yaml`).
- Si MarkItDown mejora su manejo de PDF o Excel, se puede repetir la comparación con
  el script de pruebas y reconsiderar.
