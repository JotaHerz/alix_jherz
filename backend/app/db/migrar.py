"""Aplica en orden las migraciones SQL pendientes: `python -m app.db.migrar` (spec C31, plan §7)."""
from pathlib import Path

import psycopg

from app.config import config

DIR_MIGRACIONES = Path(__file__).parent / "migraciones"
BLOQUEO_MIGRACION = 7415001      # evita que dos procesos migren a la vez


def migrar(url: str | None = None, directorio: Path = DIR_MIGRACIONES) -> list[str]:
    """Cada archivo va en su transacción con su registro: si falla, no queda a medias. Devuelve las aplicadas."""
    aplicadas = []
    with psycopg.connect(url or config.database_url, autocommit=True) as con:
        con.execute("SELECT pg_advisory_lock(%s)", (BLOQUEO_MIGRACION,))
        con.execute("CREATE TABLE IF NOT EXISTS migraciones "
                    "(version text PRIMARY KEY, aplicada timestamptz NOT NULL DEFAULT now())")
        registradas = {fila[0] for fila in con.execute("SELECT version FROM migraciones")}
        for archivo in sorted(directorio.glob("*.sql")):
            if archivo.stem in registradas:
                continue
            with con.transaction():
                con.execute(archivo.read_text(encoding="utf-8"))
                con.execute("INSERT INTO migraciones (version) VALUES (%s)", (archivo.stem,))
            aplicadas.append(archivo.stem)
    return aplicadas


if __name__ == "__main__":
    nuevas = migrar()
    print("Aplicadas: " + ", ".join(nuevas) if nuevas else "Sin migraciones pendientes.")
