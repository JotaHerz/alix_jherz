"""Administración de JHERZ (`/admin/...`): leads, informes y conversión a organización.

Todo `/admin` exige sesión de administrador (REQ-7.4); los endpoints y la sesión llegan en T13.
"""
from fastapi import APIRouter

router = APIRouter(prefix="/admin", tags=["admin"])
