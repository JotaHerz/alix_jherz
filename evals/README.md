# Evaluaciones de ALIX

Cada caso en `casos/` describe una organización ficticia: sus documentos, sus
respuestas a la encuesta y lo que un buen consultor JHERZ esperaría que ALIX
encontrara y propusiera.

## Qué se mide
- **Fidelidad:** cada hallazgo registrado cita una fuente que existe.
- **Cobertura:** ALIX encuentra los hallazgos y brechas esperados.
- **Método:** respeta la fase, pide requerimientos en vez de inventar.
- **Priorización:** las victorias rápidas esperadas quedan en la ola 1.

## Cómo crear un caso
1. Copia `casos/empresa_ficticia_01.yaml`.
2. Agrega sus documentos en `casos/<nombre>/` (datos ficticios, nunca de clientes).
3. Define `esperado`. El script `correr.py` (pendiente, etapa 1) cargará el caso
   en una base de prueba, conversará con ALIX y comparará.
