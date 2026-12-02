from pathlib import Path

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
    # Consola sin autenticación: apagada por defecto (producción). En local: ALIX_HABILITAR_CONSOLA=true
    alix_habilitar_consola: bool = False

    # Diagnóstico público (spec 001)
    turnstile_secret: str = ""                  # vacío ⇒ todo registro se rechaza (falla cerrada)
    alix_url_agenda: str = ""                   # enlace de Cal.com para la sesión de devolución (D5)
    alix_limite_registros: int = 5              # registros por IP…
    alix_limite_ventana_s: int = 600            # …en esta ventana (segundos)
    alix_confiar_proxy: bool = False            # true detrás del proxy de Render (X-Forwarded-For)


config = Configuracion()
