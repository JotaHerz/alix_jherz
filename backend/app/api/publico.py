"""Diagnóstico público de la landing (`/publico/...`): única superficie sin autenticación.

Reglas (spec 001, CLAUDE.md 9 y 10): no llama a Claude, no registra datos personales en logs
ni eventos y no guarda datos personales antes del registro con autorización (Ley 1581).
Los endpoints llegan en T08 (diagnósticos), T12 (eventos), T11 (agenda) y T14 (derechos).
"""
from fastapi import APIRouter

router = APIRouter(prefix="/publico", tags=["publico"])
