# ADR-003 · El diagnóstico de la landing reutiliza el motor de ALIX

**Estado:** propuesta · 2026-11-03 · Spec: `specs/001-diagnostico-landing/spec.md`

## Contexto
JHERZ.TECH quiere un diagnóstico gratuito en su landing como gancho comercial (spec 001).
ALIX ya tiene encuesta, puntuación, rutas de criticidad, recomendación de plan y
priorización, todo como funciones puras sobre YAML. La spec 001 v0.1 proponía un
instrumento y un índice propios.

## Decisión
1. El diagnóstico público **es** el estado `previo_al_plan` de ALIX: misma encuesta
   (v2), mismo motor, mismas rúbricas. Lo nuevo (índice 0–100, casos de uso, valor, lead
   score, informe) vive en `app/diagnostico/` y `app/informe/` y solo agrega.
2. **Sin LLM en el flujo público.** El informe usa textos parametrizados.
3. El diagnóstico **no crea una organización**. Vive en tablas propias (`prospectos`,
   `diagnosticos`…). El administrador lo convierte en organización cuando hay venta (HU-10).
4. API separada en tres routers: `/publico` (sin autenticación, con límites),
   `/admin` (sesión de administrador) y la consola actual, apagada en producción con
   `ALIX_HABILITAR_CONSOLA=false` hasta la feature 002.

## Alternativas consideradas
- **Instrumento propio para la landing:** dos métodos que divergen y un cliente que
  responde dos veces. Descartado.
- **Crear la organización desde el registro:** mezcla leads con clientes y llena la
  tabla de organizaciones de prospectos que nunca compran. Descartado.
- **Narrativa del informe con Claude:** mejor redacción, pero costo por lead, latencia y
  superficie de inyección en una página pública. Pospuesto (fuera de alcance de la spec).

## Consecuencias
- La encuesta pasa a v2 y las pruebas de ALIX que asumen 14 preguntas o 7 dimensiones se
  actualizan (T01).
- Cambiar el método actualiza a la vez la landing y ALIX; cada diagnóstico guarda la
  versión del motor para explicar resultados antiguos.
