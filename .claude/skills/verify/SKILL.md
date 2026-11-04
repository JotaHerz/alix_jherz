---
name: verify
description: Verifica una spec o tarea contra sus criterios de aceptación con evidencia ejecutada (pruebas, capturas, Lighthouse).
disable-model-invocation: true
---
Verifica: $ARGUMENTS

1. Lista los REQ y criterios de finalización de la spec (o el "Hecho cuando" de la tarea).
2. Para cada uno, ejecuta la comprobación que corresponde y guarda la evidencia:
   - backend: `cd backend && python -m pytest -q` (y `-m db` si la BD está arriba: `docker compose ps`);
   - landing: `npm test` y `npx playwright test` en `frontend/landing`;
   - rendimiento: Lighthouse en perfil móvil para `/` y `/diagnostico`;
   - visual: capturas en 360×640 y 1366×768.
3. Devuelve una tabla: REQ · comprobación · resultado (cumple / falla / no ejecutado) · evidencia.
4. No marques "cumple" sin evidencia. No declares nada "listo para producción".
