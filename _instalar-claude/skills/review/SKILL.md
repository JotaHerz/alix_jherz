---
name: review
description: Revisa el diff actual contra la spec con subagentes de código y de datos personales; reporta solo lo que afecte corrección, seguridad o requisitos.
disable-model-invocation: true
---
Revisa: $ARGUMENTS (por defecto, `git diff main...HEAD`)

1. Obtén el diff y la spec/tarea que lo motiva.
2. Lanza en paralelo los subagentes `revisor-codigo` y `revisor-datos-personales` con el diff
   y los REQ relevantes.
3. Unifica hallazgos por severidad (crítico, alto, medio, bajo): ubicación `archivo:línea`,
   impacto, corrección propuesta y REQ afectado. Descarta estilo y preferencias.
4. No apliques correcciones hasta que Jacob las apruebe; propón el orden.
