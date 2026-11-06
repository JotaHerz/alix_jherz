from pathlib import Path

from urllib.parse import urlsplit

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parents[2]          # carpeta alix/
DIR_METODOLOGIA = RAIZ / "metodologia"
DIR_ENCUESTA = RAIZ / "encuesta"
DIR_POLITICAS = RAIZ / "politicas"


def _separar_origenes(valor: str) -> list[str]:
    return [o.strip() for o in valor.split(",") if o.strip()]


def _es_origen(origen: str) -> bool:
    """Esquema y dominio exactos: el navegador compara así, y una barra final nunca coincidiría."""
    url = urlsplit(origen)
    return (url.scheme in ("http", "https") and bool(url.netloc) and "*" not in origen
            and not (url.path or url.query or url.fragment))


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
    alix_limite_eventos_max: int = 120      # [SUPUESTO] por IP y ventana; contador aparte del registro
    turnstile_secret: str = ""                        # sin secreto, el registro responde 503
    alix_url_agenda: str = ""                            # página de la sesión en Cal.com (D5)
    cal_webhook_secret: str = ""                         # sin secreto, el webhook de la agenda responde 401
    alix_cors_origenes: str = "https://www.jherz.tech,https://jherz.tech"   # separados por coma; sin comodines. La canónica es www
    resend_api_key: str = ""
    resend_webhook_secret: str = ""                      # sin secreto, el webhook responde 401
    admin_correo: str = ""
    correo_hash_secreto: str = ""                        # hash del correo tras una supresión; sin él no se suprime
    admin_hash: str = ""                                 # hash argon2 de la contraseña; sin él no se puede entrar a /admin
    sesion_secreto: str = ""                             # firma la cookie de /admin; mínimo 32 caracteres
    alix_sesion_horas: int = Field(default=8, ge=1)      # [SUPUESTO] duración de la sesión de /admin
    enlaces_secreto: str = ""                            # sin secreto no se firman enlaces
    alix_correo_remitente: str = "JHERZ.TECH <diagnostico@jherz.tech>"   # D4
    alix_url_publica: str = "https://api.jherz.tech"     # base de los enlaces firmados
    alix_url_landing: str = "https://www.jherz.tech"     # base de la política y del canal de derechos en los correos
    alix_worker_activo: bool = False                    # True en producción; apagado, nada se envía

    @field_validator("alix_cors_origenes")
    @classmethod
    def _origenes_validos(cls, valor: str) -> str:
        if not all(_es_origen(o) for o in _separar_origenes(valor)):
            raise ValueError("ALIX_CORS_ORIGENES admite solo orígenes exactos, como https://jherz.tech")
        return valor

    @property
    def cors_origenes(self) -> list[str]:
        return _separar_origenes(self.alix_cors_origenes)


config = Configuracion()
