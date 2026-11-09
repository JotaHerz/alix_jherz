"""T07: lo que se comprueba sin base de datos."""
from pathlib import Path

import yaml

from app.config import Configuracion
from app.db.migrar import DIR_MIGRACIONES

RAIZ = Path(__file__).parents[2]


def test_docker_ya_no_crea_el_esquema():
    compose = yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))
    volumenes = compose["services"]["db"]["volumes"]
    assert not [v for v in volumenes if "initdb" in v or ".sql" in v]


def test_el_puerto_de_docker_se_puede_cambiar():
    # Otro proyecto en el mismo equipo puede ocupar el 5432.
    compose = yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))
    assert compose["services"]["db"]["ports"] == ["${ALIX_DB_PUERTO:-5432}:5432"]


def test_las_migraciones_son_las_esperadas():
    assert [a.stem for a in sorted(DIR_MIGRACIONES.glob("*.sql"))] == ["000_base", "001_diagnostico_publico", "002_consola"]


def test_la_base_crea_las_tres_extensiones():
    base = (DIR_MIGRACIONES / "000_base.sql").read_text(encoding="utf-8")
    for extension in ("vector", "pgcrypto", "citext"):
        assert f"CREATE EXTENSION IF NOT EXISTS {extension};" in base


def test_esquema_sql_ya_no_existe():
    assert not (DIR_MIGRACIONES.parent / "esquema.sql").exists()


def test_el_limite_por_correo_es_3_cada_24_horas(monkeypatch):
    monkeypatch.delenv("ALIX_MAX_DIAGNOSTICOS_CORREO", raising=False)
    monkeypatch.delenv("ALIX_VENTANA_DIAGNOSTICOS_HORAS", raising=False)
    configuracion = Configuracion(_env_file=None)
    assert (configuracion.alix_max_diagnosticos_correo, configuracion.alix_ventana_diagnosticos_horas) == (3, 24)
