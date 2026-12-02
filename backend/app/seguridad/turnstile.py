"""Verificación invisible de Cloudflare Turnstile (REQ-3.7).

Falla cerrada: sin `TURNSTILE_SECRET` o si Cloudflare no responde, el envío se rechaza.
En local usa las claves de prueba de Cloudflare (secreto 1x0000000000000000000000000000000AA,
que siempre aprueba). Nunca se registra el token ni la IP.
"""
import json
import logging
import urllib.parse
import urllib.request

from app.config import config

URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
log = logging.getLogger(__name__)


class VerificadorTurnstile:
    def __init__(self, secreto: str | None = None, timeout: float = 5.0):
        self.secreto = config.turnstile_secret if secreto is None else secreto
        self.timeout = timeout

    def __call__(self, token: str, ip: str | None) -> bool:
        if not self.secreto or not token:
            return False
        datos = {"secret": self.secreto, "response": token}
        if ip:
            datos["remoteip"] = ip
        peticion = urllib.request.Request(URL, data=urllib.parse.urlencode(datos).encode(), method="POST")
        try:
            with urllib.request.urlopen(peticion, timeout=self.timeout) as r:
                return bool(json.load(r).get("success"))
        except (OSError, ValueError) as e:            # red, tiempo de espera o JSON inválido
            log.warning("Turnstile no disponible: %s", type(e).__name__)
            return False
