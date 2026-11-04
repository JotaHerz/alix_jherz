# Configuración de Claude Code para ALIX

Esta carpeta contiene lo que va en `.claude/` (las herramientas remotas no pueden escribir ahí).
Cópiala una sola vez desde la raíz de `alix/` y luego bórrala:

PowerShell:
    Copy-Item -Recurse -Force _instalar-claude\* .claude\
    Remove-Item .claude\LEEME.md; Remove-Item -Recurse _instalar-claude

Git Bash:
    cp -r _instalar-claude/. .claude/ && rm .claude/LEEME.md && rm -r _instalar-claude

Contenido: settings.json (permisos + hooks), hooks/ (proteger_rutas.py, verificar_al_terminar.py),
skills/ (specify, plan, implement, verify, review) y agents/ (revisor-codigo, revisor-datos-personales).
Los comandos existentes en .claude/commands/ no se tocan.
