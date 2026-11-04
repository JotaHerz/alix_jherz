"""Rutas del administrador, con sesión (spec REQ-7.4). Las rutas llegan en T13."""
from fastapi import APIRouter

router = APIRouter(prefix="/admin", tags=["admin"])
