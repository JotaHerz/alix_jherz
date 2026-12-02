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

    # Outbox y correo (T10, D4)
    resend_api_key: str = ""
    alix_correo_remitente: str = "JHERZ.TECH <diagnostico@jherz.tech>"
    admin_correo: str = ""                      # recibe los avisos de nuevos diagnósticos y fallas
    alix_correo_derechos: str = "datos@jherz.tech"   # canal de derechos del titular (REQ-8.1, D8)
    alix_worker_activo: bool = False            # true en producción: arranca el hilo del outbox
    alix_worker_intervalo_s: int = 20

    # Agenda (T11, D5: Cal.com)
    cal_webhook_secret: str = ""                # vacío ⇒ el webhook responde 401 (falla cerrada)
    alix_dias_recordatorio: int = 3             # REQ-6.3
    alix_hora_recordatorio_utc: int = 14        # 9:00 en Bogotá

    # Administración (T13, REQ-7.4). Hash: python -m app.seguridad.sesion_admin
    admin_usuario: str = "jacob"
    admin_hash: str = ""                        # argon2; vacío ⇒ nadie entra (falla cerrada)
    admin_sesion_horas: int = 8
    admin_intentos_login: int = 5               # intentos por IP…
    admin_ventana_login_s: int = 900            # …en 15 minutos


config = Configuracion()
