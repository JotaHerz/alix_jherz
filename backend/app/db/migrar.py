"""Migraciones SQL: `python -m app.db.migrar` (idempotente).

- `000_esquema`: `esquema.sql`, la base de ALIX. Si la base ya la tiene (docker la carga al crear
  el volumen), solo se registra; si está vacía (p. ej. Supabase), se aplica.
- Luego cada `migraciones/NNN_*.sql` no registrado, en orden, cada uno en su transacción.
Un candado de Postgres evita que dos procesos migren a la vez.
"""
import sys
from pathlib import Path

import psycopg

from app.config import config

DIR = Path(__file__).parent
BASE = "000_esquema"
CANDADO = 70_01_0001        # pg_advisory_xact_lock


def pendientes(aplicadas: set[str]) -> list[Path]:
    return [p for p in sorted((DIR / "migraciones").glob("*.sql")) if p.stem not in aplicadas]


def migrar(url: str | None = None) -> list[str]:
    """Aplica lo pendiente y devuelve las versiones aplicadas en esta corrida."""
    hechas = []
    with psycopg.connect(url or config.database_url, autocommit=True) as con:
        con.execute("CREATE TABLE IF NOT EXISTS migraciones (version text PRIMARY KEY, "
                    "aplicada timestamptz NOT NULL DEFAULT now())")
        with con.transaction():
            con.execute("SELECT pg_advisory_xact_lock(%s)", (CANDADO,))
            aplicadas = {f[0] for f in con.execute("SELECT version FROM migraciones")}
            if BASE not in aplicadas:
                if con.execute("SELECT to_regclass('public.organizaciones')").fetchone()[0] is None:
                    con.execute((DIR / "esquema.sql").read_text(encoding="utf-8"))
                    hechas.append(BASE)
                con.execute("INSERT INTO migraciones (version) VALUES (%s)", (BASE,))
            for archivo in pendientes(aplicadas):
                with con.transaction():
                    con.execute(archivo.read_text(encoding="utf-8"))
                    con.execute("INSERT INTO migraciones (version) VALUES (%s)", (archivo.stem,))
                hechas.append(archivo.stem)
    return hechas


if __name__ == "__main__":
    aplicadas = migrar(sys.argv[1] if len(sys.argv) > 1 else None)
    print("Migraciones aplicadas: " + (", ".join(aplicadas) if aplicadas else "ninguna (al dia)"))
