"""Rutas públicas, sin autenticación (spec 001). No llaman a Claude ni guardan datos personales antes del registro.

Orden del registro (plan §8): límite por IP → clave y hash → validación → campo trampa → Turnstile → diagnóstico.
El cuerpo se lee a mano porque un modelo de FastAPI lo validaría antes del límite y de la idempotencia. Validar antes de
Turnstile evita gastar su token de un solo uso cuando la persona solo tiene que corregir un dato.
"""
import hashlib
import json
import re
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import asdict
from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, BaseModel, ConfigDict, StrictBool, StringConstraints, ValidationError
from pydantic_core import PydanticCustomError

from app import metodologia
from app.config import config
from app.db.repositorio_publico import (
    Autorizacion, DatosRegistro, LimiteExcedido, NuevoRegistro, RepositorioPublico,
)
from app.diagnostico.motor import ErrorValidacion, diagnosticar, validar
from app.encuesta.puntuacion import encuesta_publica
from app.seguridad import turnstile
from app.seguridad.limite import LimitadorPorIP, ip_cliente

router = APIRouter(prefix="/publico", tags=["publico"])

MAX_CUERPO_BYTES = 64_000
AUTORIZACION_NECESARIA = "Necesitamos su autorización para enviarle el informe."
ERRORES_CON_MENSAJE_PROPIO = {"correo", "texto", "autorizacion"}
MENSAJES_POR_CAMPO = {
    "consentimiento": AUTORIZACION_NECESARIA,
    "consentimiento.acepta_informe_contacto": AUTORIZACION_NECESARIA,
}
_CORREO = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

_limitador = LimitadorPorIP(config.alix_limite_ip_max, config.alix_limite_ip_ventana_segundos)


# --- Cuerpo del registro --------------------------------------------------------------------
def _sin_caracteres_de_control(valor: str) -> str:
    """Postgres no acepta el carácter nulo y los saltos de línea no tienen lugar en estos campos."""
    if any(unicodedata.category(c) == "Cc" for c in valor):
        raise PydanticCustomError("texto", "Este dato tiene caracteres no válidos.")
    return valor


def _correo_valido(valor: str) -> str:
    if not _CORREO.fullmatch(valor):
        raise PydanticCustomError("correo", "Escriba un correo válido.")
    return valor


def _debe_aceptar(valor: bool) -> bool:
    if not valor:
        raise PydanticCustomError("autorizacion", AUTORIZACION_NECESARIA)
    return valor


def _texto(maximo: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=maximo),
                     AfterValidator(_sin_caracteres_de_control)]


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Registro(_Estricto):
    correo: Annotated[_texto(254), AfterValidator(_correo_valido)]
    nombre: _texto(200)
    organizacion: _texto(200)
    cargo: _texto(200)
    ciudad: _texto(200)
    telefono: _texto(30) | None = None


class Consentimiento(_Estricto):
    acepta_informe_contacto: Annotated[StrictBool, AfterValidator(_debe_aceptar)]
    acepta_contenido: StrictBool = False
    version_autorizacion: _texto(50)


class EnvioDiagnostico(_Estricto):
    respuestas: dict
    registro: Registro
    consentimiento: Consentimiento
    turnstile_token: _texto(2048)
    campo_trampa: str = ""


# --- Dependencias ---------------------------------------------------------------------------
def obtener_repositorio() -> RepositorioPublico:
    return RepositorioPublico()


def obtener_verificador() -> Callable[[str], bool]:
    return turnstile.verificar


def obtener_limitador() -> LimitadorPorIP:
    return _limitador


def _rechazar(codigo: int, campo: str | None, mensaje: str) -> NoReturn:
    raise HTTPException(codigo, detail={"errores": [{"campo": campo, "mensaje": mensaje}]})


def limitar_ip(request: Request, limitador: LimitadorPorIP = Depends(obtener_limitador)) -> None:
    conexion = request.client.host if request.client else None
    ip = ip_cliente(request.headers.getlist("x-forwarded-for"), config.alix_ip_saltos_proxy, conexion)
    if not limitador.permitir(ip):
        raise HTTPException(429, detail={"errores": [{"campo": None, "mensaje": "Demasiados intentos. Intente más tarde."}]},
                            headers={"Retry-After": str(limitador.ventana_segundos)})


async def leer_cuerpo(request: Request) -> bytes:
    crudo = bytearray()
    async for parte in request.stream():
        crudo += parte
        if len(crudo) > MAX_CUERPO_BYTES:
            _rechazar(413, "cuerpo", "El envío es demasiado grande.")
    return bytes(crudo)


# --- Pasos del registro ---------------------------------------------------------------------
def hash_cuerpo(cuerpo: dict) -> str:
    """Sin el token de Turnstile, que cambia en cada intento, y sin depender del orden de los campos."""
    sin_token = {k: v for k, v in cuerpo.items() if k != "turnstile_token"}
    return hashlib.sha256(json.dumps(sin_token, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _clave_idempotencia(valor: str | None) -> str:
    try:
        return str(uuid.UUID(valor or ""))
    except ValueError:
        _rechazar(422, "Idempotency-Key", "Falta una clave de envío válida.")


def _leer_json(crudo: bytes) -> tuple[dict, str]:
    try:
        cuerpo = json.loads(crudo)
        if not isinstance(cuerpo, dict):
            raise ValueError
        return cuerpo, hash_cuerpo(cuerpo)
    except (ValueError, RecursionError):
        _rechazar(422, "cuerpo", "No pudimos leer el envío.")


def _respuesta_publica(diagnostico_id: str, resultado: dict) -> dict:
    """Lista explícita: el lead score y `versiones` son internos y nunca salen al prospecto (REQ-7.1, 4.1)."""
    return {
        "diagnostico_id": diagnostico_id,
        "indice": resultado["indice"],
        "nivel": resultado["nivel"],
        "nombre_nivel": resultado["nombre_nivel"],
        "dimensiones": [{k: d[k] for k in ("dimension", "nombre", "puntaje", "nivel")} for d in resultado["dimensiones"]],
        "bloqueantes": [{"nombre": b["nombre"], "nivel": b["nivel"]} for b in resultado["bloqueantes"]],
        "mensaje_bloqueantes": resultado["mensaje_bloqueantes"],
        "url_agenda": config.alix_url_agenda or None,
    }


def _respuesta_repetida(existente: dict, huella: str) -> JSONResponse:
    if existente["hash_cuerpo"] != huella:
        _rechazar(422, "Idempotency-Key", "Esta clave ya se usó con otros datos.")
    return JSONResponse(_respuesta_publica(str(existente["id"]), existente["resultado"]), status_code=409)


def _mensaje_de_error(campo: str, error: dict) -> str:
    if campo in MENSAJES_POR_CAMPO:
        return MENSAJES_POR_CAMPO[campo]
    if error["type"] in ERRORES_CON_MENSAJE_PROPIO:
        return error["msg"]
    return "Este dato es obligatorio." if error["type"] == "missing" else "Revise este dato."


def _validar_forma(cuerpo: dict) -> EnvioDiagnostico:
    try:
        return EnvioDiagnostico.model_validate(cuerpo)
    except ValidationError as error:
        errores = []
        for e in error.errors(include_url=False, include_input=False, include_context=False):
            # La parte con el nombre del tipo (`function-after[...]`) no es un campo.
            campo = ".".join(str(p) for p in e["loc"] if not str(p).startswith(("function-", "constrained-")))
            errores.append({"campo": campo, "mensaje": _mensaje_de_error(campo, e)})
        raise HTTPException(422, detail={"errores": errores}) from None


def _validar_respuestas(respuestas: dict) -> None:
    """Contra la encuesta pública: `ctx_dolor` y cualquier pregunta no pública resultan desconocidas."""
    try:
        validar(respuestas, encuesta_publica())
    except ErrorValidacion as error:
        mensaje = "Esta pregunta es obligatoria." if error.motivo == "faltante" else "Esta respuesta no es válida."
        _rechazar(422, f"respuestas.{error.campo}", mensaje)


def _autorizaciones(consentimiento: Consentimiento) -> list[Autorizacion]:
    version = consentimiento.version_autorizacion
    datos = metodologia.politica_autorizacion()["versiones"].get(version)
    if datos is None:
        _rechazar(422, "consentimiento.version_autorizacion", "La autorización cambió. Recargue la página para verla.")
    aceptadas = {"informe": consentimiento.acepta_informe_contacto, "contenido": consentimiento.acepta_contenido}
    return [Autorizacion(finalidad, version, f["texto"], aceptadas[finalidad]) for finalidad, f in datos["finalidades"].items()]


def _comprobar_humano(envio: EnvioDiagnostico, verificar: Callable[[str], bool]) -> None:
    if envio.campo_trampa:
        _rechazar(422, None, "No pudimos procesar su envío.")
    try:
        humano = verificar(envio.turnstile_token)
    except turnstile.TurnstileNoDisponible:
        _rechazar(503, None, "No pudimos completar la verificación. Intente de nuevo en unos minutos.")
    if not humano:
        _rechazar(422, "turnstile_token", "No pudimos confirmar que es una persona. Intente de nuevo.")


# --- Rutas ----------------------------------------------------------------------------------
@router.get("/salud")
def salud() -> dict:
    """Health check de Render: no revela nada más."""
    return {"ok": True}


@router.get("/encuesta")
def encuesta(response: Response) -> dict:
    response.headers["Cache-Control"] = "max-age=300"
    return encuesta_publica()


@router.get("/autorizacion")
def autorizacion() -> dict:
    politica = metodologia.politica_autorizacion()
    vigente = politica["vigente"]
    finalidades = politica["versiones"][vigente]["finalidades"]
    return {
        "version": vigente,
        "politica_url": politica["politica_url"],
        "finalidades": [{"id": k, "obligatoria": f["obligatoria"], "texto": f["texto"]} for k, f in finalidades.items()],
    }


@router.post("/diagnosticos", status_code=201, response_model=None)
def crear_diagnostico(
    _ip: None = Depends(limitar_ip),
    crudo: bytes = Depends(leer_cuerpo),
    idempotency_key: str | None = Header(default=None),
    repo: RepositorioPublico = Depends(obtener_repositorio),
    verificar: Callable[[str], bool] = Depends(obtener_verificador),
) -> dict | JSONResponse:
    clave = _clave_idempotencia(idempotency_key)
    cuerpo, huella = _leer_json(crudo)
    existente = repo.buscar_por_clave(clave)
    if existente:
        return _respuesta_repetida(existente, huella)

    envio = _validar_forma(cuerpo)
    _validar_respuestas(envio.respuestas)
    autorizaciones = _autorizaciones(envio.consentimiento)
    _comprobar_humano(envio, verificar)

    diagnostico = diagnosticar(envio.respuestas)
    registro = NuevoRegistro(clave=clave, hash_cuerpo=huella, datos=DatosRegistro(**envio.registro.model_dump()),
                             respuestas=envio.respuestas, diagnostico=diagnostico, autorizaciones=autorizaciones)
    try:
        resultado = repo.registrar(registro)
    except LimiteExcedido:
        _rechazar(429, "registro.correo", "Este correo ya alcanzó el máximo de diagnósticos por hoy. Intente mañana.")
    if not resultado.creado:     # otra petición con la misma clave ganó la carrera
        return _respuesta_repetida(repo.buscar_por_clave(clave), huella)
    return _respuesta_publica(resultado.diagnostico_id, asdict(diagnostico))
