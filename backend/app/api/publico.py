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
from urllib.parse import urlencode, urlsplit
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Literal, NoReturn

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import (
    AfterValidator, BaseModel, ConfigDict, StrictBool, StringConstraints, ValidationError, model_validator,
)
from pydantic_core import PydanticCustomError

from app import metodologia
from app.config import config
from app.db.repositorio_publico import (
    Autorizacion, DatosRegistro, LimiteExcedido, NuevoRegistro, RepositorioPublico,
)
from app.diagnostico.motor import ErrorValidacion, diagnosticar, validar
from app.encuesta.puntuacion import encuesta_publica
from app.notificaciones.correo import firma_webhook_valida, pagina_enlace
from app.seguridad import turnstile
from app.seguridad.enlaces import EnlaceInvalido
from app.seguridad.enlaces import verificar as verificar_enlace
from app.seguridad.limite import LimitadorPorIP, ip_cliente
from app.seguridad.webhook_cal import firma_valida as firma_cal_valida

router = APIRouter(prefix="/publico", tags=["publico"])

MAX_CUERPO_BYTES = 64_000
SECCION_REGISTRO = "registro"       # el paso final del asistente, que no es una sección de la encuesta
EVENTOS_NO_ENTREGA = {"email.bounced", "email.failed"}
AUTORIZACION_NECESARIA = "Necesitamos su autorización para enviarle el informe."
ERRORES_CON_MENSAJE_PROPIO = {"correo", "texto", "autorizacion"}
MENSAJES_POR_CAMPO = {
    "consentimiento": AUTORIZACION_NECESARIA,
    "consentimiento.acepta_informe_contacto": AUTORIZACION_NECESARIA,
}
_CORREO = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_ENLACE = re.compile(r"://|\bwww\.", re.IGNORECASE)
MENSAJE_SIN_ENLACES = "Escriba este dato sin enlaces ni direcciones web."

_limitador = LimitadorPorIP(config.alix_limite_ip_max, config.alix_limite_ip_ventana_segundos)
_limitador_eventos = LimitadorPorIP(config.alix_limite_eventos_max, config.alix_limite_ip_ventana_segundos)


# --- Cuerpo del registro --------------------------------------------------------------------
def _sin_caracteres_de_control(valor: str) -> str:
    """Postgres no acepta el carácter nulo y los saltos de línea no tienen lugar en estos campos."""
    if any(unicodedata.category(c) == "Cc" for c in valor):
        raise PydanticCustomError("texto", "Este dato tiene caracteres no válidos.")
    return valor


def _sin_enlaces(valor: str) -> str:
    """No están verificados: la organización va en el PDF al titular y todos van al correo del administrador.

    Solo enlaces explícitos: buscar dominios sueltos rechazaba datos reales como "DR.JUAN" o "STA.MARTA". El nombre ya no llega al titular.
    """
    if _ENLACE.search(unicodedata.normalize("NFKC", valor)):
        raise PydanticCustomError("texto", MENSAJE_SIN_ENLACES)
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
    nombre: Annotated[_texto(200), AfterValidator(_sin_enlaces)]
    organizacion: Annotated[_texto(200), AfterValidator(_sin_enlaces)]
    cargo: Annotated[_texto(200), AfterValidator(_sin_enlaces)]
    ciudad: Annotated[_texto(200), AfterValidator(_sin_enlaces)]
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


def _detalle_valido(valor: str) -> str:
    """Viene de un área de texto: admite saltos de línea, y ningún otro carácter de control."""
    if any(unicodedata.category(c) == "Cc" and c not in "\r\n\t" for c in valor):
        raise PydanticCustomError("texto", "Este dato tiene caracteres no válidos.")
    return valor


class SolicitudDerechos(_Estricto):
    correo: Annotated[_texto(254), AfterValidator(_correo_valido)]
    tipo: Literal["consulta", "actualizacion", "supresion"]
    detalle: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
                       AfterValidator(_detalle_valido)] | None = None


def _secciones_validas() -> set[str]:
    return {s["titulo"] for s in encuesta_publica()["secciones"]} | {SECCION_REGISTRO}


class EventoEmbudo(_Estricto):
    """Sin texto libre: `seccion` sale de una lista, para que ningún dato personal pueda colarse en un evento (REQ-9.1)."""
    tipo: Literal["visita", "inicio", "abandono_seccion", "clic_agendar"]     # los demás del embudo los escribe el servidor
    sesion: uuid.UUID
    seccion: str | None = None

    @model_validator(mode="after")
    def _seccion_coherente(self) -> "EventoEmbudo":
        if self.tipo == "abandono_seccion":
            if self.seccion not in _secciones_validas():
                raise ValueError("Sección desconocida.")
        elif self.seccion is not None:
            raise ValueError("Solo el abandono lleva sección.")
        return self


# --- Dependencias ---------------------------------------------------------------------------
def obtener_repositorio() -> RepositorioPublico:
    return RepositorioPublico()


def obtener_verificador() -> Callable[[str], bool]:
    return turnstile.verificar


def obtener_limitador() -> LimitadorPorIP:
    return _limitador


def obtener_limitador_eventos() -> LimitadorPorIP:
    return _limitador_eventos


def _rechazar(codigo: int, campo: str | None, mensaje: str) -> NoReturn:
    raise HTTPException(codigo, detail={"errores": [{"campo": campo, "mensaje": mensaje}]})


def limitar_ip(request: Request, limitador: LimitadorPorIP = Depends(obtener_limitador)) -> None:
    _limitar(request, limitador)


def limitar_eventos(request: Request, limitador: LimitadorPorIP = Depends(obtener_limitador_eventos)) -> None:
    _limitar(request, limitador)


def _limitar(request: Request, limitador: LimitadorPorIP) -> None:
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


def _validar_forma(cuerpo: dict, modelo: type[_Estricto] = EnvioDiagnostico) -> _Estricto:
    try:
        return modelo.model_validate(cuerpo)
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


def _pagina(html: str, codigo: int = 200) -> HTMLResponse:
    """El token va en la URL: que no quede en buscadores, cachés ni en el Referer de otra página."""
    return HTMLResponse(html, status_code=codigo, headers={"X-Robots-Tag": "noindex", "Cache-Control": "no-store",
                                                           "Referrer-Policy": "no-referrer"})


def _enlace_rechazado() -> HTMLResponse:
    return _pagina(pagina_enlace("Este enlace no es válido", "Puede que haya vencido o que esté incompleto. "
                                 "Revise el enlace del correo o use las opciones de abajo."), 400)


def _diagnostico_de_rebote(evento: object) -> str | None:
    """Solo eventos de no entrega del correo del informe. Lo demás se ignora sin error, para que Resend no reintente."""
    if not isinstance(evento, dict) or evento.get("type") not in EVENTOS_NO_ENTREGA:
        return None
    datos = evento.get("data")
    etiquetas = datos.get("tags") if isinstance(datos, dict) else None
    if not isinstance(etiquetas, dict) or etiquetas.get("tipo") != "enviar_informe":
        return None
    try:
        return str(uuid.UUID(str(etiquetas.get("diagnostico_id"))))
    except ValueError:
        return None


def _ver_enlace(token: str, proposito: str, titulo: str, texto: str, boton: str) -> HTMLResponse:
    """Solo muestra la página: los filtros de correo abren los enlaces por su cuenta (REQ-5.10)."""
    try:
        verificar_enlace(token, proposito)
    except EnlaceInvalido:
        return _enlace_rechazado()
    return _pagina(pagina_enlace(titulo, texto, boton=boton))


def _url_agenda(base: str, diagnostico_id: str) -> str:
    """REQ-6.1. Sin nombre ni correo: quedarían en el historial del navegador y en los registros de Cal.com, y la persona los escribe allá.

    Los metadatos vuelven en el webhook y asocian la cita [VERIFICAR en T21].
    """
    consulta = urlencode({"metadata[diagnostico_id]": diagnostico_id})
    return f"{base}{'&' if urlsplit(base).query else '?'}{consulta}"


def _uuid_o_none(valor: object) -> str | None:
    try:
        return str(uuid.UUID(str(valor)))
    except ValueError:
        return None


def _fecha_o_none(valor: object) -> datetime | None:
    """Una fecha ilegible no debe perder la cita: el administrador la verá sin fecha."""
    try:
        return datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    except ValueError:
        return None


def _aplicar_evento_agenda(evento: object, repo: RepositorioPublico) -> None:
    """Lo que no se puede asociar se ignora sin error: Cal.com no debe reintentar lo que nunca va a funcionar."""
    datos = evento.get("payload") if isinstance(evento, dict) else None
    uid = datos.get("uid") if isinstance(datos, dict) else None
    if not uid or not isinstance(uid, str):
        return
    metadatos = datos.get("metadata") if isinstance(datos.get("metadata"), dict) else {}
    diagnostico_id = _uuid_o_none(metadatos.get("diagnostico_id"))
    tipo = evento.get("triggerEvent")
    if tipo == "BOOKING_CREATED" and diagnostico_id:
        repo.registrar_cita(diagnostico_id, uid, _fecha_o_none(datos.get("startTime")))
    elif tipo == "BOOKING_RESCHEDULED":
        repo.reprogramar_cita(diagnostico_id, uid, datos.get("rescheduleUid"), _fecha_o_none(datos.get("startTime")))
    elif tipo == "BOOKING_CANCELLED":
        repo.cancelar_cita(uid)


# --- Rutas ----------------------------------------------------------------------------------
@router.get("/envios/detener/{token}", response_class=HTMLResponse)
def ver_detener_envios(token: str) -> HTMLResponse:
    """Solo muestra la página: los filtros de correo abren los enlaces por su cuenta (REQ-5.10)."""
    try:
        verificar_enlace(token, "detener")
    except EnlaceInvalido:
        return _enlace_rechazado()
    return _pagina(pagina_enlace("Detener los envíos", "Si confirma, no le enviaremos el recordatorio ni contenido u ofertas.",
                                 boton="Detener los envíos"))


@router.post("/envios/detener/{token}", response_class=HTMLResponse)
def detener_envios(token: str, repo: RepositorioPublico = Depends(obtener_repositorio)) -> HTMLResponse:
    try:
        diagnostico_id = verificar_enlace(token, "detener")
    except EnlaceInvalido:
        return _enlace_rechazado()
    repo.detener_envios(diagnostico_id)
    return _pagina(pagina_enlace("Listo", "No le enviaremos más recordatorios, contenido ni ofertas."))


@router.get("/agendar/{token}", response_class=HTMLResponse)
def ver_agendar(token: str) -> HTMLResponse:
    return _ver_enlace(token, "agendar", "Agendar su sesión de devolución",
                       "Al continuar confirmamos que este correo es suyo y le mostramos los horarios disponibles para una sesión de 30 minutos.",
                       "Confirmar y agendar")


@router.post("/agendar/{token}", response_model=None)
def agendar(token: str, repo: RepositorioPublico = Depends(obtener_repositorio)) -> Response:
    try:
        diagnostico_id = verificar_enlace(token, "agendar")
    except EnlaceInvalido:
        return _enlace_rechazado()
    if not repo.confirmar_agenda(diagnostico_id):
        return _pagina(pagina_enlace("Este diagnóstico ya no está disponible", "Si necesita ayuda, escríbanos."))
    if not config.alix_url_agenda:
        return _pagina(pagina_enlace("Correo confirmado", "Gracias. Le escribiremos para coordinar la sesión."))
    return RedirectResponse(_url_agenda(config.alix_url_agenda, diagnostico_id), status_code=303,
                            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.post("/agenda/webhook")
def webhook_agenda(crudo: bytes = Depends(leer_cuerpo), x_cal_signature_256: str | None = Header(default=None),
                   repo: RepositorioPublico = Depends(obtener_repositorio)) -> dict:
    if not firma_cal_valida(crudo, x_cal_signature_256, config.cal_webhook_secret):
        raise HTTPException(401)
    try:
        evento = json.loads(crudo)
    except (ValueError, RecursionError):
        return {"ok": True}
    _aplicar_evento_agenda(evento, repo)
    return {"ok": True}


@router.post("/eventos", status_code=204)
def registrar_evento(_ip: None = Depends(limitar_eventos), crudo: bytes = Depends(leer_cuerpo),
                     repo: RepositorioPublico = Depends(obtener_repositorio)) -> Response:
    """Lee el cuerpo sin mirar el Content-Type: sendBeacon debe enviarlo como texto plano (plan §9). La IP solo cuenta en memoria."""
    cuerpo, _ = _leer_json(crudo)
    evento = _validar_forma(cuerpo, EventoEmbudo)
    repo.registrar_evento(evento.tipo, str(evento.sesion), evento.seccion)
    return Response(status_code=204)


@router.post("/derechos", status_code=202)
def solicitar_derechos(_ip: None = Depends(limitar_ip), crudo: bytes = Depends(leer_cuerpo),
                       repo: RepositorioPublico = Depends(obtener_repositorio)) -> dict:
    """La respuesta es la misma exista o no el correo (REQ-8.1): revelarlo diría quién hizo un diagnóstico."""
    cuerpo, _ = _leer_json(crudo)
    solicitud = _validar_forma(cuerpo, SolicitudDerechos)
    repo.crear_solicitud(solicitud.correo, solicitud.tipo, solicitud.detalle)
    return {"mensaje": "Si ese correo tiene datos con nosotros, le enviamos un enlace para confirmar la solicitud."}


@router.get("/derechos/confirmar/{token}", response_class=HTMLResponse)
def ver_confirmar_derechos(token: str) -> HTMLResponse:
    return _ver_enlace(token, "derechos", "Confirmar su solicitud",
                       "Si confirma, atenderemos su solicitud sobre sus datos personales.", "Confirmar la solicitud")


@router.post("/derechos/confirmar/{token}", response_class=HTMLResponse)
def confirmar_derechos(token: str, repo: RepositorioPublico = Depends(obtener_repositorio)) -> HTMLResponse:
    try:
        solicitud_id = verificar_enlace(token, "derechos")
    except EnlaceInvalido:
        return _enlace_rechazado()
    repo.confirmar_solicitud(solicitud_id)
    return _pagina(pagina_enlace("Solicitud confirmada", "Recibimos su confirmación y le responderemos a este mismo correo."))


@router.get("/derechos/eliminar/{token}", response_class=HTMLResponse)
def ver_eliminar_datos(token: str) -> HTMLResponse:
    return _ver_enlace(token, "eliminar", "Eliminar sus datos",
                       "Si confirma, solicitaremos la eliminación de sus datos y dejaremos de enviarle correos mientras la atendemos.",
                       "Eliminar mis datos")


@router.post("/derechos/eliminar/{token}", response_class=HTMLResponse)
def eliminar_datos(token: str, repo: RepositorioPublico = Depends(obtener_repositorio)) -> HTMLResponse:
    try:
        diagnostico_id = verificar_enlace(token, "eliminar")
    except EnlaceInvalido:
        return _enlace_rechazado()
    repo.solicitar_supresion_por_enlace(diagnostico_id)
    return _pagina(pagina_enlace("Solicitud recibida", "Vamos a eliminar sus datos y no le enviaremos más correos sobre este diagnóstico."))


@router.get("/contenido/confirmar/{token}", response_class=HTMLResponse)
def ver_confirmar_contenido(token: str) -> HTMLResponse:
    return _ver_enlace(token, "contenido", "Confirmar su suscripción",
                       "Si confirma, le enviaremos contenido y ofertas de otros servicios de JHERZ.TECH.", "Confirmar suscripción")


@router.post("/contenido/confirmar/{token}", response_class=HTMLResponse)
def confirmar_contenido(token: str, repo: RepositorioPublico = Depends(obtener_repositorio)) -> HTMLResponse:
    try:
        diagnostico_id = verificar_enlace(token, "contenido")
    except EnlaceInvalido:
        return _enlace_rechazado()
    if not repo.confirmar_contenido(diagnostico_id):
        return _pagina(pagina_enlace("No pudimos confirmar su suscripción",
                                     "Puede que haya detenido los envíos o que no haya elegido recibir este contenido."))
    return _pagina(pagina_enlace("Suscripción confirmada", "Gracias. Puede detener estos envíos cuando quiera."))


@router.post("/correo/webhook")
def webhook_correo(
    crudo: bytes = Depends(leer_cuerpo),
    svix_id: str | None = Header(default=None),
    svix_timestamp: str | None = Header(default=None),
    svix_signature: str | None = Header(default=None),
    repo: RepositorioPublico = Depends(obtener_repositorio),
) -> dict:
    if not firma_webhook_valida(crudo, svix_id, svix_timestamp, svix_signature, config.resend_webhook_secret):
        raise HTTPException(401)
    try:
        evento = json.loads(crudo)
    except (ValueError, RecursionError):
        return {"ok": True}
    diagnostico_id = _diagnostico_de_rebote(evento)
    if diagnostico_id:
        repo.marcar_rebote(diagnostico_id)
    return {"ok": True}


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
