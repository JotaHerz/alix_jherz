"""Prueba real de Resend con el informe del caso ficticio (T10, evidencia).

Corre en Docker (el PDF necesita WeasyPrint) con tu .env:

    docker build --target pruebas -t alix-pruebas .
    docker run --rm --env-file .env alix-pruebas python -m app.notificaciones.probar_envio TU_CORREO

Sandbox de Resend (dominio sin verificar): usa --remitente "ALIX <onboarding@resend.dev>" y envía
solo al correo dueño de la cuenta de Resend.
"""
import argparse
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml

from app.diagnostico.motor import diagnosticar
from app.notificaciones import mensajes
from app.notificaciones.correo import ErrorEnvio, Resend
from app.notificaciones.worker import pdf_del_diagnostico

CASO = Path(__file__).resolve().parents[3] / "evals" / "casos" / "empresa_ficticia_01.yaml"


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("para", help="destinatario de la prueba")
    args.add_argument("--remitente", default=None, help='p. ej. "ALIX <onboarding@resend.dev>" en sandbox')
    a = args.parse_args()

    respuestas = yaml.safe_load(CASO.read_text(encoding="utf-8"))["encuesta"]
    datos = {"id": uuid.uuid4(), "resultado": diagnosticar(respuestas), "creado": datetime.now(timezone.utc),
             "correo": a.para, "nombre": "Prueba ALIX", "organizacion": "Distribuidora Andina (ficticia)"}
    correo = mensajes.informe(datos, pdf_del_diagnostico(datos))
    try:
        identificador = Resend(remitente=a.remitente).enviar(correo)
    except ErrorEnvio as e:
        print(f"No se envio: {e}")
        return 1
    print(f"Enviado. Id de Resend: {identificador}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
