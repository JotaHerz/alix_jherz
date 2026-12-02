"""Diagnóstico público de la landing (`/publico/...`): única superficie sin autenticación.

Reglas (spec 001, CLAUDE.md 9 y 10): no llama a Claude, no registra datos personales en logs
ni eventos y no guarda datos personales antes del registro con autorización (Ley 1581).
Derechos del titular (T14): `POST /publico/derechos`; se resuelven en `/admin/derechos`.

Orden del registro: campo trampa → clave de idempotencia ya usada (409) → validación (422) →
Turnstile (403) → límite por IP (429) → motor + lead score → una transacción en la BD (201).
La validación va antes de Turnstile y del límite para que un error de digitación no gaste el
token (es de un solo uso) ni el cupo de la IP.
"""
import json
import logging
import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app import metodologia
from app.config import config
from app.db.repositorio_publico import RepositorioPublico
from app.diagnostico import lead_score
from app.diagnostico.motor import ErrorValidacion, diagnosticar
from app.seguridad.firma import firma_valida
from app.seguridad.limite import LimitePorIP, ip_cliente
from app.seguridad.turnstile import VerificadorTurnstile

router = APIRouter(prefix="/publico", tags=["publico"])
log = logging.getLogger(__name__)

CAMPOS_PUBLICOS = ("id", "tipo", "texto", "opciones", "min", "max", "obligatoria", "max_caracteres")
CORREO = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
TELEFONO = re.compile(r"^[0-9+()\s-]{7,30}$")
LARGO_MAXIMO = {"nombre": 120, "correo": 254, "organizacion": 160, "cargo": 120, "ciudad": 120}
MENSAJE_RECIBIDO = "Te enviamos el informe completo a tu correo en los próximos minutos."

_limite = LimitePorIP()


# --- Dependencias (las pruebas las reemplazan) ------------------------------------------
def obtener_repo() -> RepositorioPublico:
    return RepositorioPublico()


def obtener_verificador() -> VerificadorTurnstile:
    return VerificadorTurnstile()


def obtener_limite() -> LimitePorIP:
    return _limite


# --- Modelos ------------------------------------------------------------------------------
class Registro(BaseModel):
    nombre: str = ""
    correo: str = ""
    organizacion: str = ""
    cargo: str = ""
    ciudad: str = ""
    telefono: str | None = None


class Consentimiento(BaseModel):
    acepta_tratamiento: bool = False
    acepta_contenido: bool = False
    version_politica: str = ""


class SolicitudDiagnostico(BaseModel):
    respuestas: dict[str, int | str | list[str] | None]
    registro: Registro
    consentimiento: Consentimiento
    turnstile_token: str = ""
    campo_trampa: str = ""


# --- Encuesta y textos de autorización -----------------------------------------------------
def encuesta_publica() -> dict:
    """Encuesta sin campos internos (dimensiones, rutas_por_opcion): solo lo que se pinta (REQ-2.8)."""
    e = metodologia.encuesta()
    return {"version": e["version"], "titulo": e["titulo"], "escala": e.get("escala"),
            "secciones": [{"titulo": s["titulo"],
                           "preguntas": [{k: p[k] for k in CAMPOS_PUBLICOS if k in p} for p in s["preguntas"]]}
                          for s in e["secciones"]]}


@router.get("/encuesta")
def ver_encuesta(response: Response):
    response.headers["Cache-Control"] = "public, max-age=300"
    return encuesta_publica()


@router.get("/consentimiento")
def ver_consentimiento(response: Response):
    """Textos vigentes de autorización: la landing los muestra tal cual (REQ-3.2)."""
    response.headers["Cache-Control"] = "public, max-age=300"
    c = metodologia.consentimiento()
    v = c["versiones"][c["vigente"]]
    return {"version_politica": c["vigente"], "url_politica": v["url_politica"],
            "finalidades": {k: {"campo": f["campo"], "obligatoria": f["obligatoria"], "texto": f["texto"]}
                            for k, f in v["finalidades"].items()}}


# --- Registro del diagnóstico ----------------------------------------------------------------
def _errores_registro(r: Registro) -> dict[str, str]:
    errores = {}
    for campo, maximo in LARGO_MAXIMO.items():
        valor = getattr(r, campo).strip()
        if not valor:
            errores[f"registro.{campo}"] = "Este campo es obligatorio."
        elif len(valor) > maximo:
            errores[f"registro.{campo}"] = f"Máximo {maximo} caracteres."
    if "registro.correo" not in errores and not CORREO.match(r.correo.strip()):
        errores["registro.correo"] = "Escribe un correo válido, por ejemplo nombre@empresa.com."
    if r.telefono and r.telefono.strip() and not TELEFONO.match(r.telefono.strip()):
        errores["registro.telefono"] = "Escribe solo números, espacios, + o guiones (7 a 30 caracteres)."
    return errores


def _autorizaciones(c: Consentimiento) -> tuple[list[dict], dict[str, str]]:
    """Evidencia con el texto del SERVIDOR para la versión aceptada (REQ-3.4)."""
    politica = metodologia.consentimiento()
    version = politica["versiones"].get(c.version_politica)
    if version is None:
        return [], {"consentimiento.version_politica": "Recarga la página: la política de datos cambió."}
    filas, errores = [], {}
    for finalidad, f in version["finalidades"].items():
        aceptada = bool(getattr(c, f["campo"]))
        if f["obligatoria"] and not aceptada:
            errores[f"consentimiento.{f['campo']}"] = version["mensaje_sin_autorizacion"].strip()
        filas.append({"finalidad": finalidad, "version_politica": c.version_politica,
                      "texto_mostrado": f["texto"], "aceptada": aceptada})
    return filas, errores


def _cuerpo_publico(diagnostico_id, resultado: dict) -> dict:
    """Lo que ve el prospecto (REQ-4.1): sin lead score, sin casos de uso ni valores (van al informe)."""
    agenda = f"{config.alix_url_agenda}?metadata[diagnostico_id]={diagnostico_id}" if config.alix_url_agenda else None
    return {"diagnostico_id": str(diagnostico_id), "indice": resultado["indice"], "nivel": resultado["nivel"],
            "nombre_nivel": resultado["nombre_nivel"],
            "dimensiones": [{"dimension": d["dimension"], "nombre": d["nombre"], "puntaje": d["puntaje"]}
                            for d in resultado["dimensiones"]],
            "rutas_criticas": [{"nombre": b["nombre"], "nivel": b["nivel"]} for b in resultado["bloqueantes"]],
            "url_agenda": agenda, "mensaje": MENSAJE_RECIBIDO}


def _ya_registrado(diagnostico: dict) -> JSONResponse:
    return JSONResponse(_cuerpo_publico(diagnostico["id"], diagnostico["resultado"]), status_code=409)


def _no_valido(errores: dict[str, str]) -> HTTPException:
    return HTTPException(422, {"mensaje": "Revisa los campos marcados.", "errores": errores})


@router.post("/diagnosticos", status_code=201)
def registrar_diagnostico(datos: SolicitudDiagnostico, request: Request,
                          clave: str = Header(alias="Idempotency-Key"),
                          repo: RepositorioPublico = Depends(obtener_repo),
                          verificar: VerificadorTurnstile = Depends(obtener_verificador),
                          limite: LimitePorIP = Depends(obtener_limite)):
    try:
        clave = str(uuid.UUID(clave))
    except ValueError:
        raise _no_valido({"Idempotency-Key": "Debe ser un uuid."})
    if datos.campo_trampa.strip():
        raise HTTPException(400, "No pudimos procesar el envío.")
    if existente := repo.por_clave(clave):
        return _ya_registrado(existente)

    errores = _errores_registro(datos.registro)
    autorizaciones, errores_consentimiento = _autorizaciones(datos.consentimiento)
    errores |= errores_consentimiento
    try:
        resultado = diagnosticar(datos.respuestas)
    except ErrorValidacion as e:
        errores |= {f"respuestas.{pid}": motivo for pid, motivo in e.errores.items()}
    if errores:
        raise _no_valido(errores)

    ip = ip_cliente(request)
    if not verificar(datos.turnstile_token, ip):
        raise HTTPException(403, "No pudimos verificar que no eres un robot. Recarga la página e intenta de nuevo.")
    permitido, reintentar = limite.permitir(ip)
    if not permitido:
        raise HTTPException(429, "Recibimos varios envíos desde tu red. Intenta de nuevo en unos minutos.",
                            headers={"Retry-After": str(reintentar)})

    contexto = {k: v for k, v in datos.respuestas.items() if k.startswith("ctx_")}
    puntaje = lead_score.calcular(contexto, resultado["nivel"])["puntaje"]
    registro = {k: (v.strip() if isinstance(v, str) else v) for k, v in datos.registro.model_dump().items()}
    registro["telefono"] = registro["telefono"] or None
    r = repo.registrar_diagnostico(clave, datos.respuestas, resultado, puntaje, registro, autorizaciones)
    if not r["nuevo"]:                                # carrera con otro envío de la misma clave
        return _ya_registrado(repo.por_clave(clave))
    log.info("Diagnóstico registrado: %s", r["id"])   # solo el id (Ley 1581)
    return _cuerpo_publico(r["id"], resultado)


# --- Agenda (T11, REQ-6.2): webhook de Cal.com ------------------------------------------------
# triggerEvent → (estado de la cita, estado_agenda del diagnóstico)
EVENTOS_AGENDA = {"BOOKING_CREATED": ("agendada", "agendada"),
                  "BOOKING_RESCHEDULED": ("agendada", "agendada"),
                  "BOOKING_CANCELLED": ("cancelada", "cancelada"),
                  "MEETING_ENDED": ("realizada", "realizada")}


@router.post("/agenda/webhook")
async def webhook_agenda(request: Request, repo: RepositorioPublico = Depends(obtener_repo)):
    """Asocia la cita al diagnóstico por `metadata.diagnostico_id`. No guarda datos de los asistentes.
    401 si la firma falla; 200 aunque no pueda asociarla (evita reintentos inútiles del proveedor)."""
    cuerpo = await request.body()
    if not firma_valida(cuerpo, request.headers.get("x-cal-signature-256"), config.cal_webhook_secret):
        raise HTTPException(401, "Firma inválida.")
    try:
        evento = json.loads(cuerpo)
        datos = evento.get("payload") or {}
        estados = EVENTOS_AGENDA.get(evento.get("triggerEvent"))
        diagnostico_id = str(uuid.UUID(str((datos.get("metadata") or {}).get("diagnostico_id"))))
        referencia = str(datos["uid"])
        inicio = datetime.fromisoformat(str(datos["startTime"]).replace("Z", "+00:00"))
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"asociada": False, "motivo": "evento sin diagnóstico válido"}
    if estados is None:
        return {"asociada": False, "motivo": "evento ignorado"}
    asociada = repo.registrar_agenda(diagnostico_id, referencia, inicio, *estados)
    log.info("Webhook de agenda %s para el diagnóstico %s: %s", evento.get("triggerEvent"), diagnostico_id,
             "asociada" if asociada else "diagnóstico inexistente")
    return {"asociada": asociada}


# --- Derechos del titular (T14, REQ-8.1) --------------------------------------------------------
MENSAJE_DERECHOS = ("Recibimos tu solicitud. Te enviamos un acuse a tu correo y te responderemos dentro de "
                    "los plazos de la Ley 1581 de 2012.")
_limite_derechos = LimitePorIP()


def obtener_limite_derechos() -> LimitePorIP:
    return _limite_derechos


class SolicitudDerechos(BaseModel):
    model_config = ConfigDict(extra="forbid")
    correo: str = ""
    tipo: Literal["consulta", "actualizacion", "supresion"]
    detalle: str = ""
    turnstile_token: str = ""
    campo_trampa: str = ""


@router.post("/derechos", status_code=202)
def solicitar_derechos(datos: SolicitudDerechos, request: Request,
                       repo: RepositorioPublico = Depends(obtener_repo),
                       verificar: VerificadorTurnstile = Depends(obtener_verificador),
                       limite: LimitePorIP = Depends(obtener_limite_derechos)):
    """Consulta, actualización o supresión. La respuesta es la misma exista o no el correo (no revela
    quién se registró). El administrador la resuelve en /admin/derechos (REQ-8.2)."""
    if datos.campo_trampa.strip():
        raise HTTPException(400, "No pudimos procesar el envío.")
    correo, detalle = datos.correo.strip(), datos.detalle.strip()
    errores = {}
    if not CORREO.match(correo) or len(correo) > LARGO_MAXIMO["correo"]:
        errores["correo"] = "Escribe un correo válido, por ejemplo nombre@empresa.com."
    if len(detalle) > 1000:
        errores["detalle"] = "Máximo 1000 caracteres."
    if errores:
        raise _no_valido(errores)
    ip = ip_cliente(request)
    if not verificar(datos.turnstile_token, ip):
        raise HTTPException(403, "No pudimos verificar que no eres un robot. Recarga la página e intenta de nuevo.")
    permitido, reintentar = limite.permitir(ip)
    if not permitido:
        raise HTTPException(429, "Recibimos varios envíos desde tu red. Intenta de nuevo en unos minutos.",
                            headers={"Retry-After": str(reintentar)})
    solicitud_id = repo.registrar_solicitud_titular(correo, datos.tipo, detalle)
    log.info("Solicitud de derechos registrada: %s (%s)", solicitud_id, datos.tipo)   # sin correo (Ley 1581)
    return {"mensaje": MENSAJE_DERECHOS}


# --- Embudo (T12, REQ-9.1, 9.2) ---------------------------------------------------------------
# Lo que reporta el navegador. "Informe entregado" y "sesión agendada" no llegan por aquí: los
# registra el servidor (`diagnosticos.estado_informe`, `citas`), que es quien los conoce.
TiposEvento = Literal["visita", "inicio", "abandono", "registro_completado", "clic_agendar"]


class Evento(BaseModel):
    """Solo tipo, sesión aleatoria (sessionStorage) y sección: cualquier otro campo ⇒ 422 (sin PII)."""
    model_config = ConfigDict(extra="forbid")
    tipo: TiposEvento
    sesion: uuid.UUID
    seccion: str | None = None


def secciones_encuesta() -> set[str]:
    return {s["titulo"] for s in metodologia.encuesta()["secciones"]}


@router.post("/eventos", status_code=204)
def registrar_evento(evento: Evento, repo: RepositorioPublico = Depends(obtener_repo)):
    """Sin IP, cabeceras ni cookies: solo los tres campos del modelo. La sección debe ser un título
    de la encuesta vigente, así no cabe texto libre."""
    if evento.seccion is not None and evento.seccion not in secciones_encuesta():
        raise HTTPException(422, {"mensaje": "Sección desconocida.", "errores": {"seccion": "No existe en la encuesta."}})
    repo.registrar_evento(evento.tipo, str(evento.sesion), evento.seccion)
    return Response(status_code=204)
