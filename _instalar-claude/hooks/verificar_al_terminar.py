"""Hook Stop: no deja cerrar el turno con pruebas rotas.

- Si cambió algo en backend/, metodologia/, encuesta/ o politicas/ → pytest (sin BD ni PDF).
- Si cambió algo en frontend/landing/ y hay node_modules → npm test.
Salir con código 2 devuelve el error a Claude para que lo corrija. `stop_hook_active`
evita bucles: si ya se bloqueó una vez en este turno, deja terminar.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
BACKEND = ("backend/", "metodologia/", "encuesta/", "politicas/", "evals/")
FRONTEND = ("frontend/landing/",)


def archivos_cambiados() -> list[str] | None:
    if not shutil.which("git") or not (RAIZ / ".git").exists():
        return None                      # sin git: no sabemos qué cambió
    salida = subprocess.run(["git", "status", "--porcelain"], cwd=RAIZ,
                            capture_output=True, text=True, encoding="utf-8").stdout
    return [linea[3:].strip().strip('"') for linea in salida.splitlines() if linea.strip()]


def python_del_proyecto() -> str:
    """Prefiere el entorno virtual del proyecto (Windows o Linux/macOS)."""
    for base in (RAIZ / "backend" / ".venv", RAIZ / ".venv"):
        for exe in (base / "Scripts" / "python.exe", base / "bin" / "python"):
            if exe.exists():
                return str(exe)
    return sys.executable


def correr(cmd: list[str], cwd: Path) -> tuple[bool, str]:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode == 0, (r.stdout + r.stderr)[-3000:]


def main() -> int:
    try:
        evento = json.load(sys.stdin)
    except json.JSONDecodeError:
        evento = {}
    if evento.get("stop_hook_active"):
        return 0

    cambiados = archivos_cambiados()
    tocar_backend = cambiados is None or any(c.startswith(BACKEND) for c in cambiados)
    tocar_frontend = bool(cambiados) and any(c.startswith(FRONTEND) for c in cambiados)
    fallas = []

    if tocar_backend:
        ok, salida = correr([python_del_proyecto(), "-m", "pytest", "-q", "-x", "-m", "not db and not pdf"], RAIZ / "backend")
        if "No module named pytest" in salida:
            fallas.append("pytest no está instalado: sin pruebas no hay evidencia. "
                          "Crea backend/.venv e instala con pip install -e \".[dev]\".")
        elif not ok and "no tests ran" not in salida:
            fallas.append("pytest (backend):\n" + salida)

    landing = RAIZ / "frontend" / "landing"
    npm = shutil.which("npm")
    if tocar_frontend and npm and (landing / "node_modules").exists():
        ok, salida = correr([npm, "test", "--silent"], landing)
        if not ok:
            fallas.append("npm test (landing):\n" + salida)

    if fallas:
        print("Las pruebas no pasan. Corrige antes de terminar:\n\n" + "\n\n".join(fallas), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
