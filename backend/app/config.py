from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parents[2]          # carpeta alix/
DIR_METODOLOGIA = RAIZ / "metodologia"
DIR_ENCUESTA = RAIZ / "encuesta"
DIR_POLITICAS = RAIZ / "politicas"


class Configuracion(BaseSettings):
    model_config = SettingsConfigDict(env_file=RAIZ / ".env", extra="ignore")

    anthropic_api_key: str = ""
    alix_modelo: str = "claude-sonnet-5-5"
    alix_max_pasos_herramientas: int = 12
    database_url: str = "postgresql://alix:alix@localhost:5432/alix"
    alix_embeddings_modelo: str = "intfloat/multilingual-e5-base"
    alix_embeddings_dim: int = 768
    alix_dir_datos: Path = RAIZ / "datos"
    alix_habilitar_consola: bool = False    # True solo en desarrollo: la consola no tiene autenticación
    alix_max_diagnosticos_correo: int = 3   # REQ-3.10
    alix_ventana_diagnosticos_horas: int = 24
    alix_ip_saltos_proxy: int = Field(default=1, ge=1)   # posición de la IP real en X-Forwarded-For, desde la derecha (C29)
    alix_limite_ip_max: int = 20
    alix_limite_ip_ventana_segundos: int = 3600
    turnstile_secreto: str = ""                          # sin secreto, el registro responde 503
    alix_url_agenda: str = ""                            # vacía hasta decidir D5 (T11)


config = Configuracion()
