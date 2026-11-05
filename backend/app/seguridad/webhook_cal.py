"""Firma del webhook de Cal.com (spec REQ-6.2, ADR-004): HMAC-SHA256 del cuerpo crudo con el secreto del webhook.

La doc de Cal.com no dice la codificación; se asume hexadecimal y [VERIFICAR en T21] con un webhook real.
Tampoco trae marca de tiempo, así que una firma se puede repetir: el registro de citas es idempotente por eso.
"""
import hashlib
import hmac


def firma_valida(cuerpo: bytes, firma: str | None, secreto: str) -> bool:
    if not (firma and secreto):
        return False
    esperada = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(firma.encode(), esperada.encode())
