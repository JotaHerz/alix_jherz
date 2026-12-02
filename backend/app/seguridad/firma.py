"""Firma HMAC de webhooks (Cal.com, REQ-6.2).

Cal.com firma el cuerpo crudo con HMAC-SHA256 (hex) en el encabezado `X-Cal-Signature-256`.
[VERIFICAR en T21 con un webhook real: nombre del encabezado y formato.]
Falla cerrada: sin secreto, ninguna firma es válida.
"""
import hashlib
import hmac


def firma_valida(cuerpo: bytes, firma: str | None, secreto: str) -> bool:
    if not secreto or not firma:
        return False
    esperada = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada, firma.strip().removeprefix("sha256="))
