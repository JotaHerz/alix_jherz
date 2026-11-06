"""Rutas del administrador, con sesión (spec REQ-7.3, 7.4, 10.1, 10.2; plan §6). Solo el inicio de sesión queda abierto.

La protección va en el router `protegido`, no ruta por ruta: una ruta nueva nace cerrada. Lo que escribió el prospecto se
muestra aquí, así que las plantillas escapan todo y la CSP no permite ningún script.
"""
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import parse_qs, urlencode

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.routing import APIRoute
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BeforeValidator, Field, StringConstraints

from app.api.publico import leer_cuerpo
from app.config import config
from app.db.repositorio_admin import (
    ESTADOS, DiagnosticoSinDatos, DiagnosticoYaConvertido, Filtros, RepositorioAdmin, SecretoFaltante, SolicitudSinConfirmar,
    SolicitudYaResuelta,
)
from app.encuesta.puntuacion import encuesta_publica
from app.informe.render import generar_pdf
from app.notificaciones.outbox import COLOMBIA
from app.rutas.criticidad import desde_respuestas
from app.seguridad import sesion_admin
from app.seguridad.limite import LimitadorPorIP, ip_cliente

INTENTOS_LOGIN = 5           # plan §6
VENTANA_LOGIN_SEGUNDOS = 900
POR_PAGINA = 50
CABECERAS_PRIVADAS = {
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                               "frame-ancestors 'none'; base-uri 'none'",
}

_plantillas = Environment(loader=FileSystemLoader(Path(__file__).parent / "plantillas"), autoescape=True,
                          undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
_limitador_login = LimitadorPorIP(INTENTOS_LOGIN, VENTANA_LOGIN_SEGUNDOS)


class RutaAdmin(APIRoute):
    """Datos personales en todas las respuestas: ninguna se guarda en cachés ni se muestra dentro de otra página."""

    def get_route_handler(self) -> Callable:
        original = super().get_route_handler()

        async def manejador(request: Request) -> Response:
            respuesta = await original(request)
            respuesta.headers.update(CABECERAS_PRIVADAS)
            return respuesta

        return manejador


class SesionRequerida(Exception):
    """Se responde en `responder_sin_sesion`: un navegador ve el formulario y un cliente de API, JSON."""


# --- Dependencias ---------------------------------------------------------------------------
def obtener_repositorio() -> RepositorioAdmin:
    return RepositorioAdmin()


def obtener_limitador_login() -> LimitadorPorIP:
    return _limitador_login


def obtener_generador_pdf() -> Callable[..., bytes]:
    return generar_pdf


def exigir_sesion(alix_admin: str | None = Cookie(default=None)) -> None:
    if not sesion_admin.valida(alix_admin):
        raise SesionRequerida


def _vacio_es_ninguno(valor: object) -> object:
    """Un formulario del navegador envía los filtros sin llenar como texto vacío."""
    return None if valor == "" else valor


# Los límites van en el tipo interno: puestos en Query, también se aplicarían al None.
Sector = Annotated[Annotated[str, StringConstraints(max_length=100)] | None, BeforeValidator(_vacio_es_ninguno), Query()]
Nivel = Annotated[Annotated[int, Field(ge=1, le=5)] | None, BeforeValidator(_vacio_es_ninguno), Query()]
ScoreMin = Annotated[Annotated[int, Field(ge=0, le=100)] | None, BeforeValidator(_vacio_es_ninguno), Query()]
Estado =Annotated[Literal["registrado", "informe_entregado", "informe_no_entregado", "sesion_agendada"] | None,
                   BeforeValidator(_vacio_es_ninguno), Query()]
Pagina = Annotated[int, Query(ge=1, le=100_000)]


def leer_filtros(sector: Sector = None, nivel: Nivel = None, score_min: ScoreMin = None, estado: Estado = None) -> Filtros:
    return Filtros(sector=sector, nivel=nivel, score_min=score_min, estado=estado)


# --- Respuestas -----------------------------------------------------------------------------
def _pagina(plantilla: str, codigo: int = 200, **contexto) -> HTMLResponse:
    return HTMLResponse(_plantillas.get_template(plantilla).render(**contexto), status_code=codigo)


def _pagina_login(codigo: int = 200, error: str | None = None, cabeceras: dict | None = None) -> HTMLResponse:
    respuesta = _pagina("admin_login.html.j2", codigo, error=error)
    respuesta.headers.update(cabeceras or {})
    return respuesta


def _quiere_html(request: Request) -> bool:
    return "text/html" in request.headers.get("accept", "")


def responder_sin_sesion(request: Request, _error: SesionRequerida) -> Response:
    if _quiere_html(request):
        respuesta: Response = _pagina_login(401)
    else:
        respuesta = JSONResponse({"detail": "Se requiere iniciar sesión."}, status_code=401)
    respuesta.headers.update(CABECERAS_PRIVADAS)
    return respuesta


def _sector_opciones() -> list[dict]:
    preguntas = (p for s in encuesta_publica()["secciones"] for p in s["preguntas"])
    return next(p for p in preguntas if p["id"] == "ctx_sector")["opciones"]


def _enlace_pagina(filtros: Filtros, pagina: int) -> str:
    valores = {k: v for k, v in vars(filtros).items() if v is not None}
    return "/admin/?" + urlencode({**valores, "pagina": pagina})


def _detalle_o_404(repo: RepositorioAdmin, diagnostico_id: uuid.UUID) -> dict:
    detalle = repo.detalle(str(diagnostico_id))
    if detalle is None:
        raise HTTPException(404, "Ese diagnóstico no existe.")
    return detalle


def _con_recomendacion(detalle: dict) -> dict:
    """Se calcula desde las respuestas guardadas: no hay que repetir la encuesta ni encender la consola (REQ-10.1)."""
    return {**detalle, "recomendacion_plan": desde_respuestas(detalle["respuestas"])["recomendacion_plan"]}


# --- Inicio de sesión: lo único sin sesión ----------------------------------------------------
router = APIRouter(prefix="/admin", tags=["admin"], route_class=RutaAdmin)
protegido = APIRouter(dependencies=[Depends(exigir_sesion)], route_class=RutaAdmin)


@router.get("/login", response_class=HTMLResponse)
def ver_login() -> HTMLResponse:
    return _pagina_login()


@router.post("/login", response_class=HTMLResponse)
def entrar(request: Request, crudo: bytes = Depends(leer_cuerpo),
           limitador: LimitadorPorIP = Depends(obtener_limitador_login)) -> Response:
    if not sesion_admin.configurada():
        return _pagina_login(503, "El acceso no está configurado.")
    conexion = request.client.host if request.client else None
    if not limitador.permitir(ip_cliente(request.headers.getlist("x-forwarded-for"), config.alix_ip_saltos_proxy, conexion)):
        return _pagina_login(429, "Demasiados intentos. Intente más tarde.", {"Retry-After": str(limitador.ventana_segundos)})
    try:
        contrasena = parse_qs(crudo.decode("utf-8", "replace"), max_num_fields=5).get("contrasena", [""])[0]
    except ValueError:       # más campos de los que tiene el formulario
        return _pagina_login(401, "La contraseña no es correcta.")
    try:
        correcta = sesion_admin.contrasena_valida(contrasena)
    except sesion_admin.ConfiguracionInvalida:
        return _pagina_login(503, "El acceso no está configurado.")
    except sesion_admin.VerificacionOcupada:
        return _pagina_login(503, "Hay demasiados intentos en este momento. Intente de nuevo en unos segundos.", {"Retry-After": "5"})
    if not correcta:
        return _pagina_login(401, "La contraseña no es correcta.")
    respuesta = RedirectResponse("/admin/", status_code=303)
    respuesta.set_cookie(sesion_admin.COOKIE, sesion_admin.crear(), max_age=config.alix_sesion_horas * 3600, path="/admin",
                         httponly=True, secure=True, samesite="strict")
    return respuesta


@protegido.post("/logout")
def salir(alix_admin: str | None = Cookie(default=None)) -> Response:
    sesion_admin.revocar(alix_admin)
    respuesta = RedirectResponse("/admin/login", status_code=303)
    respuesta.delete_cookie(sesion_admin.COOKIE, path="/admin", httponly=True, secure=True, samesite="strict")
    return respuesta


# --- Listado --------------------------------------------------------------------------------
@protegido.get("/diagnosticos")
def listar(filtros: Filtros = Depends(leer_filtros), pagina: Pagina = 1,
           por_pagina: Annotated[int, Query(ge=1, le=100)] = POR_PAGINA,
           repo: RepositorioAdmin = Depends(obtener_repositorio)) -> dict:
    return {**repo.listar(filtros, pagina, por_pagina), "pagina": pagina, "por_pagina": por_pagina}


@protegido.get("/", response_class=HTMLResponse)
def panel(filtros: Filtros = Depends(leer_filtros), pagina: Pagina = 1,
          repo: RepositorioAdmin = Depends(obtener_repositorio)) -> HTMLResponse:
    resultado = repo.listar(filtros, pagina, POR_PAGINA)
    hay_siguiente = pagina * POR_PAGINA < resultado["total"]
    return _pagina("admin_lista.html.j2", filtros=filtros, total=resultado["total"], diagnosticos=resultado["diagnosticos"],
                   estados=ESTADOS, sectores=_sector_opciones(), pagina=pagina,
                   anterior=_enlace_pagina(filtros, pagina - 1) if pagina > 1 else None,
                   siguiente=_enlace_pagina(filtros, pagina + 1) if hay_siguiente else None)


# --- Detalle, informe y conversión ------------------------------------------------------------
@protegido.get("/diagnosticos/{diagnostico_id}")
def detalle(diagnostico_id: uuid.UUID, repo: RepositorioAdmin = Depends(obtener_repositorio)) -> dict:
    return _con_recomendacion(_detalle_o_404(repo, diagnostico_id))


@protegido.get("/diagnosticos/{diagnostico_id}/ver", response_class=HTMLResponse)
def ver_detalle(diagnostico_id: uuid.UUID, repo: RepositorioAdmin = Depends(obtener_repositorio)) -> HTMLResponse:
    return _pagina("admin_detalle.html.j2", d=_con_recomendacion(_detalle_o_404(repo, diagnostico_id)), estados=ESTADOS)


@protegido.get("/diagnosticos/{diagnostico_id}/informe.pdf")
def informe_pdf(diagnostico_id: uuid.UUID, repo: RepositorioAdmin = Depends(obtener_repositorio),
                generar: Callable[..., bytes] = Depends(obtener_generador_pdf)) -> Response:
    """No se guarda: se regenera desde el diagnóstico (REQ-5.7). El nombre del archivo lleva el id, no un dato personal."""
    d = _detalle_o_404(repo, diagnostico_id)
    pdf = generar(d["resultado"], organizacion=d["organizacion"], fecha=d["creado"].astimezone(COLOMBIA).date())
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="informe-{diagnostico_id}.pdf"'})


@protegido.post("/diagnosticos/{diagnostico_id}/convertir", status_code=201, response_model=None)
def convertir(diagnostico_id: uuid.UUID, request: Request,
              repo: RepositorioAdmin = Depends(obtener_repositorio)) -> dict | Response:
    id_texto = str(diagnostico_id)
    try:
        organizacion_id = repo.convertir(id_texto, config.admin_correo)
    except LookupError:
        raise HTTPException(404, "Ese diagnóstico no existe.") from None
    except DiagnosticoYaConvertido as error:
        if _quiere_html(request):
            return RedirectResponse(f"/admin/diagnosticos/{id_texto}/ver", status_code=303)
        raise HTTPException(409, {"mensaje": "Este diagnóstico ya se convirtió.",
                                  "organizacion_id": error.organizacion_id}) from None
    except DiagnosticoSinDatos:
        raise HTTPException(409, {"mensaje": "Los datos del titular ya se suprimieron: no se puede convertir."}) from None
    if _quiere_html(request):
        return RedirectResponse(f"/admin/diagnosticos/{id_texto}/ver", status_code=303)
    return {"organizacion_id": organizacion_id, "diagnostico_id": id_texto, "convertido_por": config.admin_correo}


# --- Derechos del titular ------------------------------------------------------------------------
@protegido.get("/derechos")
def listar_derechos(repo: RepositorioAdmin = Depends(obtener_repositorio)) -> dict:
    return {"solicitudes": repo.solicitudes()}


@protegido.get("/derechos/ver", response_class=HTMLResponse)
def ver_derechos(repo: RepositorioAdmin = Depends(obtener_repositorio)) -> HTMLResponse:
    return _pagina("admin_derechos.html.j2", solicitudes=repo.solicitudes(), por_revisar=None, zona=COLOMBIA)


@protegido.post("/derechos/{solicitud_id}/resolver", response_model=None)
def resolver_derechos(solicitud_id: uuid.UUID, request: Request,
                      repo: RepositorioAdmin = Depends(obtener_repositorio)) -> dict | Response:
    try:
        resultado = repo.resolver(str(solicitud_id), config.admin_correo)
    except LookupError:
        raise HTTPException(404, "Esa solicitud no existe.") from None
    except SolicitudYaResuelta:
        raise HTTPException(409, "Esta solicitud ya se resolvió.") from None
    except SolicitudSinConfirmar:
        raise HTTPException(409, "El titular aún no confirma esta solicitud.") from None
    except SecretoFaltante:
        raise HTTPException(503, "Falta CORREO_HASH_SECRETO: no se borró nada.") from None
    if not _quiere_html(request):
        return resultado
    # Lo que queda por revisar solo se conoce ahora: los datos ya se borraron y redirigir lo perdería.
    if resultado.get("organizaciones_conservadas") or resultado.get("citas_por_cancelar"):
        return _pagina("admin_derechos.html.j2", solicitudes=repo.solicitudes(), por_revisar=resultado, zona=COLOMBIA)
    return RedirectResponse("/admin/derechos/ver", status_code=303)


router.include_router(protegido)
