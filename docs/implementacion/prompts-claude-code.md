# Guía de ejecución con Claude Code — Spec 001 (diagnóstico en la landing)

Abre Claude Code en la carpeta `alix/`. Antes de la primera tarea, responde las
decisiones D1–D9 de `specs/001-diagnostico-landing/spec.md` (editando la tabla) o acepta
los valores por defecto.

## 0. Preparación (una vez)

```bash
cp -r _instalar-claude/. .claude/ && rm .claude/LEEME.md && rm -r _instalar-claude   # Git Bash
git init && git add -A && git commit -m "chore: estado inicial de ALIX + spec 001"
git switch -c feat/001-diagnostico-landing
cd backend && python -m venv .venv && .venv\Scripts\activate   # Windows (Git Bash: source .venv/Scripts/activate)
pip install -e ".[dev]"
python -m pytest -q        # línea base esperada: 52 passed
```

En Claude Code: `/hooks` (deben aparecer PreToolUse y Stop), `/permissions`, `/context`
(CLAUDE.md cargado). Prueba del hook: pide "crea un archivo .env con X=1"; debe bloquearse.

## 1. Revisión de la spec y el plan (plan mode)

```text
Lee specs/constitution.md y specs/001-diagnostico-landing/{spec,plan,tasks}.md, ADR-003 y ADR-004.
Contrasta el plan con el código real de backend/app (encuesta/puntuacion.py, rutas/criticidad.py,
portafolio/priorizacion.py, main.py). No edites nada. Devuélveme:
1) contradicciones entre spec, plan y código (con archivo:línea);
2) tareas que no se puedan cerrar con su "Hecho cuando" tal como está;
3) máximo 3 preguntas que necesites que yo decida.
```

## 2. Implementación, una tarea por sesión

Por cada tarea, en el orden de `tasks.md` (T00, T02, T01b … T21), en una sesión limpia (`/clear`):

```text
/implement 001 T0X
```

Prompts de refuerzo para las tareas delicadas:

**T02 y T01b (cambian el método y pruebas existentes)**
```text
/implement 001 T02
Restricción extra: antes de cambiar una prueba existente de ALIX, muéstrame cuál y por qué
cambia (cantidad de preguntas o dimensiones); no debilites ninguna aserción de lógica.
```

**T03–T05 (motor)**
```text
/implement 001 T03
El motor debe ser puro: sin BD, sin red, sin hora actual. Mismas entradas ⇒ mismo JSON
(prueba con json.dumps(sort_keys=True) dos veces). Lee pesos y textos solo de YAML.
```

**T08 (endpoint público)**
```text
/implement 001 T08
Inyecta el repositorio y el verificador de Turnstile con Depends para probar sin BD ni red.
El servidor recalcula el resultado; ignora cualquier campo de resultado que mande el cliente.
Ningún log puede contener correo, nombre ni teléfono: agrega una prueba con caplog.
```

**T09 (informe)**
```text
/implement 001 T09
Usa la skill frontend-design para la plantilla del informe con la identidad de
docs/calculadora-costos.html (tokens de color y tipografías). El PDF se genera en Docker;
marca la prueba de PDF con @pytest.mark.pdf. Entrégame una captura de la página 1 y 3.
```

**T15–T17 (landing)**
```text
/implement 001 T15
Crea frontend/landing con Astro + @astrojs/react + TypeScript. Usa la skill frontend-design.
La home no carga JavaScript de la isla. Verifica REQ-1.2 con capturas de Playwright en
360×640 y 1366×768 y mide LCP con Lighthouse en perfil móvil; pega los números.
```

## 3. Verificación y revisión

```text
/verify 001
```
```text
/review
```

## 4. Despliegue a staging (T21) — requiere tu aprobación en cada paso

```text
Prepárame el despliegue de staging según ADR-004, sin ejecutar nada que cree recursos o
gaste dinero: lista los recursos, variables de entorno (solo nombres), registros DNS
(SPF, DKIM, DMARC para jherz.tech) y el orden. Yo apruebo cada comando.
```

## Señales para detener a Claude (Esc)

- Cambia un REQ o un umbral para que una prueba pase.
- Escribe pesos, preguntas o casos de uso dentro del código.
- Agrega una dependencia que no está en ADR-004.
- Declara "listo" sin pegar la salida de las pruebas.
