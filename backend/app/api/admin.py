"""Administración de JHERZ (`/admin/...`): leads, informes y conversión a organización (T13).

Todo `/admin` exige sesión (REQ-7.4) salvo el formulario de entrada (`GET|POST /admin/login`).
- JSON: `GET /admin/diagnosticos` (filtros REQ-7.3, paginado), `GET /admin/diagnosticos/{id}`,
  `GET /admin/diagnosticos/{id}/informe.pdf` (regenerado), `POST /admin/diagnosticos/{id}/convertir`.
- Derechos del titular (T14): `GET /admin/derechos`, `POST /admin/derechos/{id}/resolver`.
- Vista mínima server-side: `GET /admin/` (lista con filtros), `GET /admin/panel/{id}` (detalle) y
  `GET /admin/panel-derechos`.
Logs: solo ids (Ley 1581). Las respuestas llevan `Cache-Control: no-store` (middleware en main.py).
"""
import logging
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import BaseModel, ConfigDict, Field

from app import metodologia
from app.config import config
from app.db.repositorio_admin import (ESTADOS, DiagnosticoInexistente, RepositorioAdmin, SinNombre,
                                      SolicitudInexistente, SolicitudYaResuelta, YaConvertido)
from app.rutas.criticidad import desde_respuestas
from app.seguridad.limite import LimitePorIP, ip_cliente
from app.seguridad.sesion_admin import COOKIE, SesionesAdmin, credenciales_validas

router = APIRouter(prefix="/admin", tags=["admin"])
log = logging.getLogger(__name__)
_plantillas = Environment(loader=FileSystemLoader(Path(__file__).parent / "plantillas_admin"),
                          autoescape=select_autoescape(["html", "j2"]))
_sesiones = SesionesAdmin()
_limite_login = LimitePorIP(config.admin_intentos_login, config.admin_ventana_login_s)
Estado = Literal["registrado", "informe_entregado", "informe_no_entregado", "sesion_agendada"]
NOMBRES_ESTADO = {"registrado": "Registrado", "informe_entregado": "Informe entregado",
                  "informe_no_entregado": "Informe no entregado", "sesion_agendada": "Sesión agendada"}
assert set(NOMBRES_ESTADO) == set(ESTADOS)


# --- Dependencias (las pruebas las reemplazan) ------------------------------------------
def obtener_repo() -> RepositorioAdmin:
    return RepositorioAdmin()


def obtener_sesiones() -> SesionesAdmin:
    return _sesiones


def obtener_limite_login() -> LimitePorIP:
    return _limite_login


def obtener_verificador():
    return credenciales_validas


def usuario_actual(request: Request, sesiones: SesionesAdmin = Depends(obtener_sesiones)) -> str | None:
    return sesiones.usuario(request.cookies.get(COOKIE))


def requerir_admin(usuario: str | None = Depends(usuario_actual)) -> str:
    if usuario is None:
        raise HTTPException(401, "Inicia sesión como administrador.")
    return usuario


def _id_valido(diagnostico_id: str) -> str:
    try:
        return str(uuid.UUID(diagnostico_id))
    except ValueError:
        raise HTTPException(404, "Diagnóstico no encontrado.")


def _pagina(plantilla: str, status_code: int = 200, **datos) -> HTMLResponse:
    return HTMLResponse(_plantillas.get_template(plantilla).render(**datos), status_code=status_code)


# --- Entrada y salida -----------------------------------------------------------------------
@router.get("/login", response_class=HTMLResponse)
def formulario_login():
    return _pagina("login.html.j2")


@router.post("/login")
def entrar(request: Request, usuario: str = Form(""), contrasena: str = Form(""),
           sesiones: SesionesAdmin = Depends(obtener_sesiones),
           limite: LimitePorIP = Depends(obtener_limite_login),
           verificar=Depends(obtener_verificador)):
    permitido, reintentar = limite.permitir(ip_cliente(request))
    if not permitido:
        respuesta = _pagina("login.html.j2", 429, error="Demasiados intentos. Espera unos minutos.")
        respuesta.headers["Retry-After"] = str(reintentar)
        return respuesta
    if not verificar(usuario, contrasena):
        log.warning("Intento de entrada fallido a /admin")
        return _pagina("login.html.j2", 401, error="Usuario o contraseña incorrectos.")
    respuesta = RedirectResponse("/admin/", status_code=303)
    respuesta.set_cookie(COOKIE, sesiones.abrir(usuario.strip()), max_age=config.admin_sesion_horas * 3600,
                         path="/", secure=True, httponly=True, samesite="strict")
    return respuesta


@router.post("/logout")
def salir(request: Request, _: str = Depends(requerir_admin), sesiones: SesionesAdmin = Depends(obtener_sesiones)):
    sesiones.cerrar(request.cookies.get(COOKIE))
    respuesta = RedirectResponse("/admin/login", status_code=303)
    respuesta.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return respuesta


# --- API JSON ---------------------------------------------------------------------------------
class Filtros(BaseModel):
    sector: str | None = Field(None, max_length=160)
    nivel: int | None = Field(None, ge=1, le=5)
    score_min: int | None = Field(None, ge=0, le=100)
    estado: Estado | None = None
    pagina: int = Field(1, ge=1)
    por_pagina: int = Field(25, ge=1, le=100)


def _fila_lista(d: dict) -> dict:
    return {"id": str(d["id"]), "creado": d["creado"].isoformat(), "nombre": d["nombre"],
            "organizacion": d["organizacion"], "cargo": d["cargo"], "ciudad": d["ciudad"],
            "suprimido": d["suprimido"] is not None, "sector": d["sector"], "indice": d["indice"],
            "nivel": d["nivel"], "lead_score": d["lead_score"], "estado_informe": d["estado_informe"],
            "estado_agenda": d["estado_agenda"],
            "organizacion_id": str(d["organizacion_id"]) if d["organizacion_id"] else None}


@router.get("/diagnosticos")
def listar(filtros: Filtros = Query(), _: str = Depends(requerir_admin),
           repo: RepositorioAdmin = Depends(obtener_repo)):
    r = repo.listar_diagnosticos(**filtros.model_dump())
    return {**r, "diagnosticos": [_fila_lista(d) for d in r["diagnosticos"]]}


def _detalle(repo: RepositorioAdmin, diagnostico_id: str) -> dict:
    d = repo.datos_diagnostico(diagnostico_id)
    if d is None:
        raise HTTPException(404, "Diagnóstico no encontrado.")
    recomendado = desde_respuestas(d["respuestas"])["recomendacion_plan"]["recomendado"]
    autorizaciones = repo.autorizaciones(d["prospecto_id"]) if d["prospecto_id"] else []
    return {
        "id": str(d["id"]), "creado": d["creado"].isoformat(),
        "prospecto": {k: d[k] for k in ("nombre", "correo", "organizacion", "cargo", "ciudad", "telefono")}
        | {"suprimido": d["suprimido"] is not None},
        "sector": d["sector"], "indice": d["indice"], "nivel": d["nivel"],
        "nombre_nivel": d["resultado"]["nombre_nivel"], "lead_score": d["lead_score"],
        "dimensiones": [{"nombre": x["nombre"], "puntaje": x["puntaje"]} for x in d["resultado"]["dimensiones"]],
        "plan_recomendado": {"clave": recomendado, "nombre": metodologia.planes()[recomendado]["nombre"]},
        "estado_informe": d["estado_informe"], "estado_agenda": d["estado_agenda"],
        "citas": [{"inicio": c["inicio"].isoformat(), "estado": c["estado"]} for c in repo.citas(d["id"])],
        "autorizaciones": [{"finalidad": a["finalidad"], "aceptada": a["aceptada"],
                            "version_politica": a["version_politica"], "fecha": a["fecha"].isoformat()}
                           for a in autorizaciones],
        "respuestas": d["respuestas"], "versiones": d["versiones"],
        "organizacion_id": str(d["organizacion_id"]) if d["organizacion_id"] else None,
        "convertido_por": d["convertido_por"],
    }


@router.get("/diagnosticos/{diagnostico_id}")
def ver(diagnostico_id: str, _: str = Depends(requerir_admin), repo: RepositorioAdmin = Depends(obtener_repo)):
    return _detalle(repo, _id_valido(diagnostico_id))


def generar_pdf(datos: dict) -> bytes:
    from app.notificaciones.worker import pdf_del_diagnostico    # WeasyPrint: solo en Docker
    return pdf_del_diagnostico(datos)


def obtener_generador_pdf():
    return generar_pdf


@router.get("/diagnosticos/{diagnostico_id}/informe.pdf")
def informe_pdf(diagnostico_id: str, _: str = Depends(requerir_admin), repo: RepositorioAdmin = Depends(obtener_repo),
                generar=Depends(obtener_generador_pdf)):
    diagnostico_id = _id_valido(diagnostico_id)
    datos = repo.datos_diagnostico(diagnostico_id)
    if datos is None:
        raise HTTPException(404, "Diagnóstico no encontrado.")
    try:
        contenido = generar(datos)
    except ImportError:
        raise HTTPException(503, "El PDF solo se genera en el contenedor (WeasyPrint).")
    return Response(contenido, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="informe-{diagnostico_id}.pdf"'})


class Conversion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nombre: str | None = Field(None, max_length=160)


def _convertir(repo: RepositorioAdmin, diagnostico_id: str, usuario: str, nombre: str | None) -> str:
    try:
        org = repo.convertir(diagnostico_id, usuario, nombre)
    except DiagnosticoInexistente:
        raise HTTPException(404, "Diagnóstico no encontrado.")
    except YaConvertido as e:
        raise HTTPException(409, {"mensaje": "Este diagnóstico ya se convirtió.", "organizacion_id": e.organizacion_id})
    except SinNombre:
        raise HTTPException(422, "Indica el nombre de la organización: el titular pidió suprimir sus datos.")
    log.info("Diagnóstico %s convertido en la organización %s", diagnostico_id, org)
    return org


@router.post("/diagnosticos/{diagnostico_id}/convertir", status_code=201)
def convertir(diagnostico_id: str, datos: Conversion | None = None, usuario: str = Depends(requerir_admin),
              repo: RepositorioAdmin = Depends(obtener_repo)):
    """REQ-10.1, 10.2: organización sin plan con las respuestas copiadas; la recomendación de plan
    queda disponible en `GET /organizaciones/{id}/recomendacion-plan` sin repetir la encuesta."""
    org = _convertir(repo, _id_valido(diagnostico_id), usuario, datos.nombre if datos else None)
    return {"organizacion_id": org, "diagnostico_id": diagnostico_id, "convertido_por": usuario,
            "recomendacion_plan": f"/organizaciones/{org}/recomendacion-plan"}


# --- Derechos del titular (T14, REQ-8.2) -----------------------------------------------------------
EstadoSolicitud = Literal["pendiente", "resuelta", "rechazada"]


class Resolucion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["resuelta", "rechazada"]


def _fila_solicitud(s: dict) -> dict:
    return {"id": str(s["id"]), "correo": s["correo"], "tipo": s["tipo"], "detalle": s["detalle"],
            "estado": s["estado"], "creado": s["creado"].isoformat(),
            "resuelto": s["resuelto"].isoformat() if s["resuelto"] else None, "resuelto_por": s["resuelto_por"]}


@router.get("/derechos")
def listar_derechos(estado: EstadoSolicitud | None = None, _: str = Depends(requerir_admin),
                    repo: RepositorioAdmin = Depends(obtener_repo)):
    return {"solicitudes": [_fila_solicitud(s) for s in repo.solicitudes_titular(estado)]}


def preguntas_texto_libre() -> list[str]:
    """Respuestas que pueden contener datos personales: se borran al suprimir."""
    return [p["id"] for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "texto"]


def _resolver(repo: RepositorioAdmin, solicitud_id: str, decision: str, usuario: str) -> dict:
    try:
        solicitud_id = str(uuid.UUID(solicitud_id))
    except ValueError:
        raise HTTPException(404, "Solicitud no encontrada.")
    conservar = metodologia.consentimiento()["supresion"]["conservar_respuestas_anonimizadas"]
    try:
        r = repo.resolver_solicitud(solicitud_id, decision, usuario, conservar, preguntas_texto_libre())
    except SolicitudInexistente:
        raise HTTPException(404, "Solicitud no encontrada.")
    except SolicitudYaResuelta as e:
        raise HTTPException(409, f"La solicitud ya está {e.estado}.")
    log.info("Solicitud de derechos %s: %s (%s diagnósticos anonimizados)", solicitud_id, decision,
             r["diagnosticos_anonimizados"])
    return r


@router.post("/derechos/{solicitud_id}/resolver")
def resolver_derechos(solicitud_id: str, datos: Resolucion, usuario: str = Depends(requerir_admin),
                      repo: RepositorioAdmin = Depends(obtener_repo)):
    """Una supresión `resuelta` borra los datos personales del titular (REQ-8.2). La respuesta al
    titular la escribe el administrador desde el canal de derechos."""
    return _resolver(repo, solicitud_id, datos.decision, usuario)


# --- Vista mínima server-side --------------------------------------------------------------------
def _no_autorizado() -> HTMLResponse:
    return _pagina("login.html.j2", 401, error="Inicia sesión para continuar.")


@router.get("/", response_class=HTMLResponse)
def panel(request: Request, usuario: str | None = Depends(usuario_actual),
          repo: RepositorioAdmin = Depends(obtener_repo)):
    if usuario is None:
        return _no_autorizado()
    try:
        filtros = Filtros(**{k: v for k, v in request.query_params.items() if v != "" and k in Filtros.model_fields})
    except ValueError:
        filtros = Filtros()
    r = repo.listar_diagnosticos(**filtros.model_dump())
    sectores = next(p["opciones"] for s in metodologia.encuesta()["secciones"] for p in s["preguntas"]
                    if p["id"] == "ctx_sector")
    return _pagina("lista.html.j2", usuario=usuario, filtros=filtros, total=r["total"],
                   diagnosticos=[_fila_lista(d) for d in r["diagnosticos"]], sectores=sectores,
                   estados=NOMBRES_ESTADO, paginas=max(1, -(-r["total"] // filtros.por_pagina)))


@router.get("/panel/{diagnostico_id}", response_class=HTMLResponse)
def panel_detalle(diagnostico_id: str, usuario: str | None = Depends(usuario_actual),
                  repo: RepositorioAdmin = Depends(obtener_repo)):
    if usuario is None:
        return _no_autorizado()
    return _pagina("detalle.html.j2", usuario=usuario, d=_detalle(repo, _id_valido(diagnostico_id)))


@router.post("/panel/{diagnostico_id}/convertir")
def panel_convertir(diagnostico_id: str, nombre: str = Form(""), usuario: str | None = Depends(usuario_actual),
                    repo: RepositorioAdmin = Depends(obtener_repo)):
    if usuario is None:
        return _no_autorizado()
    diagnostico_id = _id_valido(diagnostico_id)
    _convertir(repo, diagnostico_id, usuario, nombre[:160] or None)
    return RedirectResponse(f"/admin/panel/{diagnostico_id}", status_code=303)


@router.get("/panel-derechos", response_class=HTMLResponse)
def panel_derechos(usuario: str | None = Depends(usuario_actual), repo: RepositorioAdmin = Depends(obtener_repo)):
    if usuario is None:
        return _no_autorizado()
    return _pagina("derechos.html.j2", usuario=usuario,
                   solicitudes=[_fila_solicitud(s) for s in repo.solicitudes_titular()])


@router.post("/panel-derechos/{solicitud_id}/resolver")
def panel_resolver_derechos(solicitud_id: str, decision: str = Form(""), usuario: str | None = Depends(usuario_actual),
                            repo: RepositorioAdmin = Depends(obtener_repo)):
    if usuario is None:
        return _no_autorizado()
    if decision not in ("resuelta", "rechazada"):
        raise HTTPException(422, "Decisión inválida.")
    _resolver(repo, solicitud_id, decision, usuario)
    return RedirectResponse("/admin/panel-derechos", status_code=303)
