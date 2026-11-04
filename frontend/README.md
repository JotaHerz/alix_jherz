# Consola de ALIX

Interfaz web basada en el prototipo visual de ALIX y el sistema de diseño
JHERZ.TECH (fondo oscuro, azul eléctrico, Montserrat + Michroma).

## Vistas previstas
1. **Organizaciones** — lista y creación.
2. **Encuesta** — formulario generado desde `GET /encuesta`.
3. **Documentos** — carga de PDF/Excel (`POST /organizaciones/{id}/documentos`).
4. **Conversación con ALIX** — chat con el registro de acciones de cada turno.
5. **Fases** — avance, entregables faltantes, requerimientos abiertos y botón de aprobación.
6. **Portafolio** — matriz valor/esfuerzo y olas.
7. **Valor** — tablero de KPIs (`GET /organizaciones/{id}/valor`).

Stack sugerido: React + Vite + TypeScript. Se construye en la etapa 4 de la hoja de ruta.
