# ALIX · JHERZ.TECH

**La inteligencia que impulsa tu transformación.**

ALIX es un agente de transformación digital que trabaja con la metodología
JHERZ *"Del diagnóstico al valor"*. Se alimenta con los documentos de una
organización (PDF, Excel) y con una encuesta de madurez digital, y a partir de
ahí construye, fase por fase, el andamiaje completo del proyecto:

1. **Análisis del negocio** — entiende procesos, objetivos y dolores.
2. **Diagnóstico de madurez y habilidades digitales** — puntúa dimensiones y brechas.
3. **Portafolio de automatizaciones y herramientas** — prioriza por valor, esfuerzo, adopción y tipo.
4. **Implementación por generación de valor** — planes de trabajo, responsables y entregables.
5. **Medición del valor** — línea base, KPIs y valor real entregado.

En cada fase ALIX pide los requerimientos que faltan, arma el plan, evalúa el
avance y ayuda con la implementación. Un consultor JHERZ aprueba cada cierre.

## Arranque rápido

```bash
cp .env.example .env            # pon tu ANTHROPIC_API_KEY
docker compose up -d db
cd backend
pip install -e ".[dev,conversores,embeddings]"
uvicorn app.main:app --reload
```

La consola y `/docs` están apagados por defecto porque no tienen autenticación. Para usarlos en
tu equipo, pon `ALIX_HABILITAR_CONSOLA=true` en `.env`; nunca en producción.

Luego abre el proyecto en Claude Code: `CLAUDE.md` le da todo el contexto.

## Documentación

- [Arquitectura](docs/arquitectura.md)
- [Hoja de ruta](docs/hoja-de-ruta.md)
- [Metodología JHERZ](metodologia/README.md)
- [Encuesta de madurez](encuesta/madurez_digital.yaml)

---
JHERZ.TECH · Datos que deciden. Tecnología que transforma.
