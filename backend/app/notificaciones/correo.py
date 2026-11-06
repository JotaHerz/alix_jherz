"""Contenido de los correos y envío por Resend (spec REQ-5.1, 5.4, 5.8, 5.9, 6.3, 7.2).

Armar un correo solo depende de sus datos, sin reloj: un reintento debe enviar exactamente lo mismo, porque con otro
contenido bajo la misma clave de idempotencia Resend responde 409. Por eso los enlaces vencen a partir de `creado`.
Los errores llevan un código y nunca el texto del proveedor, que podría incluir el correo del titular.
"""
import base64
import binascii
import hashlib
import hmac
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app import metodologia
from app.config import config
from app.seguridad.enlaces import VIGENCIA_CONFIRMACION_DIAS, VIGENCIA_CORREOS_DIAS, firmar

URL_ENVIO = "https://api.resend.com/emails"
TIEMPO_MAXIMO_SEGUNDOS = 30.0
TOLERANCIA_WEBHOOK_SEGUNDOS = 300       # [SUPUESTO] la doc de Svix pide una tolerancia sin dar la cifra
PREFIJO_SECRETO = "whsec_"
NOMBRE_ADJUNTO = "informe-diagnostico-jherz.pdf"
MOTIVO_NO_ENTREGADO = "informe_no_entregado"
TEXTO_ELIMINAR = "No lo solicité / eliminar mis datos"
ETIQUETAS_TIPO_SOLICITUD = {"consulta": "Consulta", "actualizacion": "Actualización", "supresion": "Supresión"}

_plantillas = Environment(loader=FileSystemLoader(Path(__file__).parent / "plantillas"), autoescape=True,
                          undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)


class ErrorEnvio(Exception):
    def __init__(self, codigo: str):
        super().__init__(codigo)
        self.codigo = codigo


@dataclass(frozen=True)
class Adjunto:
    nombre: str
    contenido: bytes


@dataclass(frozen=True)
class Mensaje:
    para: str
    asunto: str
    html: str
    adjuntos: tuple[Adjunto, ...] = ()
    etiquetas: dict = field(default_factory=dict)


@dataclass(frozen=True)
class DatosEnvio:
    """Lo necesario para armar los correos de un diagnóstico. Sin prospecto (supresión), `correo` es None."""
    diagnostico_id: str
    correo: str | None
    nombre: str | None
    organizacion: str | None
    cargo: str | None
    ciudad: str | None
    telefono: str | None
    sector: str
    indice: int
    lead_score_inicial: int
    estado_agenda: str
    creado: datetime
    resultado: dict
    acepta_contenido: bool
    contenido_confirmado: bool
    envios_detenidos: bool
    mas_reciente: bool
    supresion_pendiente: bool = False


@dataclass(frozen=True)
class DatosSolicitud:
    """Una solicitud de derechos. Tras una supresión, `correo` es None y la cola no envía nada."""
    solicitud_id: str
    correo: str | None
    tipo: str
    detalle: str | None
    creado: datetime
    diagnostico_id: str | None      # el más reciente del titular: de ahí sale el enlace para eliminar


# --- Resend -----------------------------------------------------------------------------------
class ProveedorResend:
    def __init__(self, api_key: str, remitente: str | None = None, cliente: httpx.Client | None = None):
        self._api_key = api_key
        self._remitente = remitente or config.alix_correo_remitente
        self._cliente = cliente or httpx.Client(timeout=TIEMPO_MAXIMO_SEGUNDOS)

    def _cuerpo(self, mensaje: Mensaje) -> dict:
        cuerpo = {"from": self._remitente, "to": [mensaje.para], "subject": mensaje.asunto, "html": mensaje.html,
                  "tags": [{"name": k, "value": v} for k, v in mensaje.etiquetas.items()]}
        if mensaje.adjuntos:
            cuerpo["attachments"] = [{"filename": a.nombre, "content": base64.b64encode(a.contenido).decode()}
                                     for a in mensaje.adjuntos]
        return cuerpo

    def enviar(self, mensaje: Mensaje, clave: str) -> str:
        """Devuelve el id del correo en Resend. La clave es válida 24 horas según su documentación."""
        try:
            respuesta = self._cliente.post(URL_ENVIO, json=self._cuerpo(mensaje), headers={
                "Authorization": f"Bearer {self._api_key}", "Idempotency-Key": clave})
        except httpx.HTTPError:
            raise ErrorEnvio("resend_red") from None
        if respuesta.status_code >= 400:
            raise ErrorEnvio(f"resend_{respuesta.status_code}")
        try:
            return str(respuesta.json()["id"])
        except (ValueError, KeyError, TypeError):
            raise ErrorEnvio("resend_respuesta_invalida") from None


def firma_webhook_valida(cuerpo: bytes, id_mensaje: str | None, marca: str | None, firma: str | None, secreto: str,
                         ahora: float | None = None) -> bool:
    """Esquema de Svix: HMAC-SHA256 de `id.marca.cuerpo`, con el secreto en base64 tras `whsec_`. Puede venir más de una firma."""
    if not (id_mensaje and marca and firma and secreto):
        return False
    try:
        clave = base64.b64decode(secreto.removeprefix(PREFIJO_SECRETO), validate=True)
        vencida = abs((time.time() if ahora is None else ahora) - int(marca)) > TOLERANCIA_WEBHOOK_SEGUNDOS
    except (ValueError, OverflowError, binascii.Error):
        return False
    if vencida or not clave:
        return False
    esperada = base64.b64encode(hmac.new(clave, f"{id_mensaje}.{marca}.".encode() + cuerpo, hashlib.sha256).digest())
    for candidata in firma.split():
        version, _, valor = candidata.partition(",")
        if version == "v1" and hmac.compare_digest(valor.encode(), esperada):
            return True
    return False


# --- Contenido --------------------------------------------------------------------------------
def _enlace(ruta: str, proposito: str, datos: DatosEnvio) -> str:
    expira = datos.creado + timedelta(days=VIGENCIA_CORREOS_DIAS)
    return f"{config.alix_url_publica}/publico/{ruta}/{firmar(proposito, datos.diagnostico_id, expira)}"


def _etiquetas(tipo: str, datos: DatosEnvio) -> dict:
    """Resend las devuelve en el webhook: ubican el rebote aunque el resultado del envío aún no se haya guardado."""
    return {"tipo": tipo, "diagnostico_id": datos.diagnostico_id}


def _canal_derechos() -> dict:
    """REQ-8.1: el canal se indica en cada correo al titular, y no vence como los enlaces firmados."""
    return {"url_derechos": f"{config.alix_url_landing}/derechos", "url_politica": f"{config.alix_url_landing}/politica-datos"}


def _sin_canal() -> dict:
    return {"url_derechos": None, "url_politica": None}


def _html_titular(datos: DatosEnvio, titulo: str, parrafos: list[str], botones: list[dict], detener: bool = False) -> str:
    return _plantillas.get_template("correo.html.j2").render(
        # Sin el nombre: no está verificado, y un tercero que escriba este correo podría poner ahí cualquier texto (C27, R1).
        titulo=titulo, saludo="Hola:", parrafos=parrafos, botones=botones, filas=[], **_canal_derechos(),
        aviso="Si no lo solicitó, es posible que alguien haya escrito su correo por error. Puede ignorar este mensaje o usar este enlace:",
        enlaces_pie=[{"texto": TEXTO_ELIMINAR, "url": _enlace("derechos/eliminar", "eliminar", datos)}]
        + ([{"texto": "Detener estos envíos", "url": _enlace("envios/detener", "detener", datos)}] if detener else []))


def correo_informe(datos: DatosEnvio, pdf: bytes) -> Mensaje:
    botones = [{"texto": "Agendar", "url": _enlace("agendar", "agendar", datos)}]
    if datos.acepta_contenido and not datos.contenido_confirmado:
        botones.append({"texto": "Confirmar suscripción", "url": _enlace("contenido/confirmar", "contenido", datos)})
    html = _html_titular(datos, "Su informe de madurez digital", [
        "Adjuntamos el informe de su diagnóstico de madurez digital.",
        f"Su índice es {datos.indice} de 100, en el nivel {datos.resultado['nombre_nivel']}. "
        "En el informe encontrará sus brechas, los casos de uso sugeridos y una hoja de ruta. Las cifras de valor son orientativas.",
        "Le invitamos a agendar una sesión de devolución para revisar juntos los resultados.",
    ], botones)
    return Mensaje(para=datos.correo, asunto="Su informe de madurez digital · JHERZ.TECH", html=html,
                   adjuntos=(Adjunto(NOMBRE_ADJUNTO, pdf),), etiquetas=_etiquetas("enviar_informe", datos))


def correo_recordatorio(datos: DatosEnvio) -> Mensaje:
    html = _html_titular(datos, "¿Agendamos su sesión de devolución?", [
        "Hace unos días le enviamos el informe de su diagnóstico de madurez digital.",
        "Si le resulta útil, podemos revisar juntos los resultados en una sesión de devolución. Este es el único recordatorio que le enviaremos.",
    ], [{"texto": "Agendar", "url": _enlace("agendar", "agendar", datos)}], detener=True)
    return Mensaje(para=datos.correo, asunto="¿Agendamos su sesión de devolución? · JHERZ.TECH", html=html,
                   etiquetas=_etiquetas("recordatorio", datos))


def _etiqueta_sector(sector: str) -> str:
    for seccion in metodologia.encuesta()["secciones"]:
        for pregunta in seccion["preguntas"]:
            if pregunta["id"] == "ctx_sector":
                return next((o["etiqueta"] for o in pregunta["opciones"] if o["id"] == sector), sector)
    return sector


def _plan_recomendado(resultado: dict) -> str:
    recomendacion = resultado["recomendacion_plan"]
    return next((o["nombre"] for o in recomendacion["opciones"] if o["plan"] == recomendacion["recomendado"]),
                recomendacion["recomendado"])


def _en_una_linea(texto: str) -> str:
    return " ".join(texto.split())


def correo_admin(datos: DatosEnvio, motivo: str | None = None) -> Mensaje:
    no_entregado = motivo == MOTIVO_NO_ENTREGADO
    titulo = "El informe no se entregó" if no_entregado else "Nuevo diagnóstico registrado"
    html = _plantillas.get_template("correo.html.j2").render(
        titulo=titulo, saludo=None, botones=[], aviso=None, enlaces_pie=[], **_sin_canal(),
        parrafos=[f"Se agotaron los reintentos o el correo rebotó. Conviene contactar a esta persona por otro medio: sus datos están en {config.alix_url_publica}/admin/diagnosticos/{datos.diagnostico_id}/ver"]
        if no_entregado else [f"El detalle y los datos de contacto están en {config.alix_url_publica}/admin/diagnosticos/{datos.diagnostico_id}/ver"],
        # Solo lo que pide REQ-7.2: estas copias quedan en el buzón y en Resend, fuera del alcance de una supresión.
        filas=[("Nombre", datos.nombre), ("Organización", datos.organizacion), ("Sector", _etiqueta_sector(datos.sector)),
               ("Índice", datos.indice), ("Lead score inicial", datos.lead_score_inicial),
               ("Plan recomendado", _plan_recomendado(datos.resultado)),
               ("Agenda", datos.estado_agenda.replace("_", " ").capitalize()),
               ("Diagnóstico", datos.diagnostico_id)])
    return Mensaje(para=config.admin_correo, asunto=_en_una_linea(f"{titulo}: {datos.organizacion}"), html=html,
                   etiquetas=_etiquetas("notificar_admin", datos))


def _enlace_de_solicitud(ruta: str, proposito: str, recurso_id: str, datos: DatosSolicitud, dias: int) -> str:
    return f"{config.alix_url_publica}/publico/{ruta}/{firmar(proposito, recurso_id, datos.creado + timedelta(days=dias))}"


def correo_confirmar_derechos(datos: DatosSolicitud) -> Mensaje:
    """El botón de este correo es la verificación del titular (REQ-8.1): sin él, la solicitud no se atiende."""
    enlaces_pie = []
    if datos.diagnostico_id:
        enlaces_pie.append({"texto": TEXTO_ELIMINAR, "url": _enlace_de_solicitud(
            "derechos/eliminar", "eliminar", datos.diagnostico_id, datos, VIGENCIA_CORREOS_DIAS)})
    html = _plantillas.get_template("correo.html.j2").render(
        titulo="Confirme su solicitud", saludo="Hola:", filas=[], enlaces_pie=enlaces_pie, **_canal_derechos(),
        parrafos=[f"Recibimos una solicitud de {ETIQUETAS_TIPO_SOLICITUD[datos.tipo].lower()} de sus datos personales.",
                  f"Para atenderla necesitamos que la confirme. Este enlace vence en {VIGENCIA_CONFIRMACION_DIAS} días."],
        botones=[{"texto": "Confirmar la solicitud", "url": _enlace_de_solicitud(
            "derechos/confirmar", "derechos", datos.solicitud_id, datos, VIGENCIA_CONFIRMACION_DIAS)}],
        aviso="Si no lo solicitó, es posible que alguien haya escrito su correo por error. Puede ignorar este mensaje o usar este enlace:")
    return Mensaje(para=datos.correo, asunto="Confirme su solicitud de datos · JHERZ.TECH", html=html,
                   etiquetas={"tipo": "confirmar_derechos", "solicitud_id": datos.solicitud_id})


def correo_admin_derechos(datos: DatosSolicitud) -> Mensaje:
    tipo = ETIQUETAS_TIPO_SOLICITUD[datos.tipo]
    html = _plantillas.get_template("correo.html.j2").render(
        titulo="Solicitud de derechos confirmada", saludo=None, botones=[], aviso=None, enlaces_pie=[], **_sin_canal(),
        parrafos=[f"El titular la confirmó. El correo y el detalle se consultan, y la solicitud se resuelve, en {config.alix_url_publica}/admin/derechos/ver"],
        filas=[("Tipo", tipo), ("Solicitud", datos.solicitud_id)])
    return Mensaje(para=config.admin_correo, asunto=f"Solicitud de derechos: {tipo}", html=html,
                   etiquetas={"tipo": "notificar_derechos", "solicitud_id": datos.solicitud_id})


def pagina_enlace(titulo: str, texto: str, boton: str | None = None) -> str:
    """Página de un enlace firmado. Con `boton`, muestra el formulario POST que hace el cambio."""
    return _plantillas.get_template("pagina_enlace.html.j2").render(titulo=titulo, texto=texto, boton=boton, **_canal_derechos())
