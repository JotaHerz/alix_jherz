"""Envío de correos (D4: `diagnostico@jherz.tech` vía Resend). Sin dependencias: urllib.

Ley 1581: nunca se registra el destinatario ni el cuerpo. Los errores llevan solo el tipo y el
código HTTP (el mensaje del proveedor puede repetir el correo).
"""
import base64
import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol

from app.config import config

URL_RESEND = "https://api.resend.com/emails"


@dataclass
class Correo:
    para: str
    asunto: str
    html: str
    texto: str
    adjuntos: list[tuple[str, bytes]] = field(default_factory=list)     # (nombre, contenido)


class ErrorEnvio(Exception):
    """Falla de envío. `str(e)` no contiene datos personales: se guarda en trabajos.ultimo_error."""


class Proveedor(Protocol):
    def enviar(self, correo: Correo) -> str: ...


class Resend:
    def __init__(self, api_key: str | None = None, remitente: str | None = None, timeout: float = 20.0):
        self.api_key = config.resend_api_key if api_key is None else api_key
        self.remitente = remitente or config.alix_correo_remitente
        self.timeout = timeout

    def enviar(self, correo: Correo) -> str:
        if not self.api_key:
            raise ErrorEnvio("Sin RESEND_API_KEY")
        cuerpo = {"from": self.remitente, "to": [correo.para], "subject": correo.asunto,
                  "html": correo.html, "text": correo.texto,
                  "attachments": [{"filename": n, "content": base64.b64encode(c).decode()}
                                  for n, c in correo.adjuntos]}
        peticion = urllib.request.Request(URL_RESEND, data=json.dumps(cuerpo).encode(), method="POST",
                                          headers={"Authorization": f"Bearer {self.api_key}",
                                                   "Content-Type": "application/json",
                                                   "User-Agent": "alix-diagnostico/1.0"})
        try:
            with urllib.request.urlopen(peticion, timeout=self.timeout) as r:
                return json.load(r).get("id", "")
        except urllib.error.HTTPError as e:
            raise ErrorEnvio(f"Resend respondió HTTP {e.code}") from None
        except (OSError, ValueError) as e:
            raise ErrorEnvio(f"Resend no disponible: {type(e).__name__}") from None
