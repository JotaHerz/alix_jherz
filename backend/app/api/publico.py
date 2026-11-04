"""Rutas públicas, sin autenticación (spec 001). No llaman a Claude ni guardan datos personales antes del registro."""
from fastapi import APIRouter

router = APIRouter(prefix="/publico", tags=["publico"])


@router.get("/salud")
def salud() -> dict:
    """Health check de Render: no revela nada más."""
    return {"ok": True}
