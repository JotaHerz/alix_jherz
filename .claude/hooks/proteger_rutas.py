"""Hook PreToolUse: bloquea escrituras en secretos y datos de clientes.

Claude Code envía por stdin un JSON con tool_name y tool_input. Salir con código 2
bloquea la acción y muestra stderr a Claude.
"""
import json
import sys
from pathlib import PurePath

PROHIBIDOS_EXACTOS = {".env"}
PROHIBIDOS_PREFIJO = ("datos/", ".git/")


def bloqueado(ruta: str, raiz: str) -> str | None:
    p = PurePath(ruta.replace("\\", "/"))
    try:
        relativa = p.relative_to(PurePath(raiz.replace("\\", "/"))).as_posix()
    except ValueError:
        relativa = p.as_posix()
    if p.name in PROHIBIDOS_EXACTOS or (p.name.startswith(".env.") and p.name != ".env.example"):
        return f"'{relativa}' guarda secretos. Edítalo tú a mano; usa .env.example para documentar variables."
    if relativa.startswith(PROHIBIDOS_PREFIJO) or "/datos/" in f"/{relativa}":
        return f"'{relativa}' contiene datos de clientes o de git. No se modifica desde Claude Code."
    return None


def main() -> int:
    try:
        evento = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    entrada = evento.get("tool_input") or {}
    ruta = entrada.get("file_path") or entrada.get("notebook_path") or ""
    if not ruta:
        return 0
    motivo = bloqueado(ruta, evento.get("cwd") or "")
    if motivo:
        print(f"Bloqueado por .claude/hooks/proteger_rutas.py: {motivo}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
