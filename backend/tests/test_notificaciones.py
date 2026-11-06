"""T10: enlaces firmados, firma del webhook, proveedor y contenido de los correos (spec REQ-5.4, 5.8-5.10, 6.4, 7.2).

La cola contra Postgres real está en `test_outbox_db.py`.
"""
import base64
import json
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import publico
from app.config import Configuracion, config
from app.main import crear_app
from app.notificaciones.correo import (
    Adjunto, DatosEnvio, ErrorEnvio, Mensaje, ProveedorResend, correo_admin, correo_informe, correo_recordatorio,
    firma_webhook_valida,
)
from app.seguridad.enlaces import EnlaceInvalido, firmar, verificar

SECRETO = "secreto-de-prueba"
AHORA = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)
ID = "6b1f0c58-3a55-4d0e-9d7e-0f6f6f0a1b2c"
PDF = b"%PDF-1.7 falso"


@pytest.fixture(autouse=True)
def _configuracion(monkeypatch):
    monkeypatch.setattr(config, "enlaces_secreto", SECRETO)
    monkeypatch.setattr(config, "alix_url_publica", "https://api.ejemplo.co")
    monkeypatch.setattr(config, "admin_correo", "admin@ejemplo.co")
    monkeypatch.setattr(config, "alix_correo_remitente", "JHERZ.TECH <diagnostico@jherz.tech>")


def _datos(**cambios) -> DatosEnvio:
    base = dict(diagnostico_id=ID, correo="ana@empresa.co", nombre="Ana Ruiz", organizacion="Empresa SAS", cargo="Gerente",
                ciudad="Bogotá", telefono=None, sector="salud", indice=37, lead_score_inicial=64, estado_agenda="sin_agendar",
                creado=AHORA, resultado={"nombre_nivel": "Exploratorio", "recomendacion_plan": {
                    "recomendado": "profesional", "opciones": [{"plan": "profesional", "nombre": "Profesional"}]}},
                acepta_contenido=False, contenido_confirmado=False, envios_detenidos=False, mas_reciente=True)
    return DatosEnvio(**{**base, **cambios})


# --- Enlaces firmados -----------------------------------------------------------------------
def test_un_enlace_valido_devuelve_su_id():
    assert verificar(firmar("detener", ID, AHORA + timedelta(days=1)), "detener", AHORA) == ID


def test_el_enlace_es_determinista_para_que_un_reintento_envie_el_mismo_correo():
    expira = AHORA + timedelta(days=30)
    assert firmar("agendar", ID, expira) == firmar("agendar", ID, expira)


def test_enlace_vencido_se_rechaza():
    token = firmar("detener", ID, AHORA)
    assert verificar(token, "detener", AHORA - timedelta(seconds=1)) == ID
    with pytest.raises(EnlaceInvalido):
        verificar(token, "detener", AHORA)


def test_enlace_de_otro_proposito_se_rechaza():
    with pytest.raises(EnlaceInvalido):
        verificar(firmar("detener", ID, AHORA + timedelta(days=1)), "agendar", AHORA)


def _alterar_carga(token: str) -> str:
    carga, firma = token.split(".")
    relleno = carga + "=" * (-len(carga) % 4)
    original = base64.urlsafe_b64decode(relleno).decode()
    otro = original.replace(ID, str(uuid.uuid4()))
    return base64.urlsafe_b64encode(otro.encode()).decode().rstrip("=") + "." + firma


def test_cambiar_el_id_invalida_la_firma():
    with pytest.raises(EnlaceInvalido):
        verificar(_alterar_carga(firmar("detener", ID, AHORA + timedelta(days=1))), "detener", AHORA)


@pytest.mark.parametrize("token", ["", "x", "a.b", "a.b.c", "😀.😀", "%%%.%%%"])
def test_token_mal_formado_se_rechaza(token):
    with pytest.raises(EnlaceInvalido):
        verificar(token, "detener", AHORA)


def test_firmado_con_otro_secreto_se_rechaza(monkeypatch):
    token = firmar("detener", ID, AHORA + timedelta(days=1))
    monkeypatch.setattr(config, "enlaces_secreto", "otro")
    with pytest.raises(EnlaceInvalido):
        verificar(token, "detener", AHORA)


def test_sin_secreto_no_firma_ni_verifica(monkeypatch):
    token = firmar("detener", ID, AHORA + timedelta(days=1))
    monkeypatch.setattr(config, "enlaces_secreto", "")
    with pytest.raises(ValueError):
        firmar("detener", ID, AHORA + timedelta(days=1))
    with pytest.raises(EnlaceInvalido):
        verificar(token, "detener", AHORA)


# --- Firma del webhook ----------------------------------------------------------------------
# Vector de la doc de Svix: docs.svix.com/receiving/verifying-payloads/how-manual
VECTOR = dict(cuerpo=b'{"event_type":"ping","data":{"success":true}}', id_mensaje="msg_loFOjxBNrRLzqYUf",
              marca="1731705121", firma="v1,rAvfW3dJ/X/qxhsaXPOyyCGmRKsaKWcsNccKXlIktD0=",
              secreto="whsec_plJ3nmyCDGBKInavdOK15jsl", ahora=1731705121)


def test_acepta_el_vector_oficial_de_svix():
    assert firma_webhook_valida(**VECTOR) is True


@pytest.mark.parametrize("cambio", [
    {"cuerpo": b'{"event_type":"ping","data":{"success":false}}'},
    {"id_mensaje": "msg_otro"},
    {"marca": "1731705122", "ahora": 1731705122},
    {"secreto": "whsec_b3Rybw=="},
    {"firma": "v1,AAAA"},
    {"firma": "v2,rAvfW3dJ/X/qxhsaXPOyyCGmRKsaKWcsNccKXlIktD0="},
    {"firma": ""},
    {"secreto": ""},
    {"marca": "no-es-numero"},
    {"secreto": "whsec_%%%no-base64"},
])
def test_rechaza_firmas_que_no_coinciden(cambio):
    assert firma_webhook_valida(**{**VECTOR, **cambio}) is False


def test_acepta_si_una_de_varias_firmas_coincide():
    assert firma_webhook_valida(**{**VECTOR, "firma": f'v1,AAAA {VECTOR["firma"]} v2,BBBB'}) is True


@pytest.mark.parametrize("desfase, valida", [(0, True), (299, True), (-299, True), (301, False), (-301, False)])
def test_rechaza_marcas_de_tiempo_viejas_o_futuras(desfase, valida):
    assert firma_webhook_valida(**{**VECTOR, "ahora": VECTOR["ahora"] + desfase}) is valida


# --- Proveedor ------------------------------------------------------------------------------
def _proveedor(respuesta: httpx.Response | Exception, peticiones: list | None = None) -> ProveedorResend:
    def manejar(peticion: httpx.Request) -> httpx.Response:
        if peticiones is not None:
            peticiones.append(peticion)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta
    return ProveedorResend("re_clave", remitente="JHERZ <d@jherz.tech>", cliente=httpx.Client(transport=httpx.MockTransport(manejar)))


MENSAJE = Mensaje(para="ana@empresa.co", asunto="Asunto", html="<p>Hola</p>", adjuntos=(Adjunto("i.pdf", PDF),),
                  etiquetas={"tipo": "enviar_informe", "diagnostico_id": ID})


def test_envia_con_clave_de_idempotencia_adjunto_y_etiquetas():
    peticiones: list[httpx.Request] = []
    assert _proveedor(httpx.Response(200, json={"id": "email-1"}), peticiones).enviar(MENSAJE, "trabajo-7") == "email-1"
    peticion = peticiones[0]
    assert str(peticion.url) == "https://api.resend.com/emails"
    assert peticion.headers["authorization"] == "Bearer re_clave"
    assert peticion.headers["idempotency-key"] == "trabajo-7"
    cuerpo = json.loads(peticion.content)
    assert cuerpo["from"] == "JHERZ <d@jherz.tech>" and cuerpo["to"] == ["ana@empresa.co"]
    assert cuerpo["attachments"] == [{"filename": "i.pdf", "content": base64.b64encode(PDF).decode()}]
    assert {"name": "diagnostico_id", "value": ID} in cuerpo["tags"]


def test_sin_adjuntos_no_envia_el_campo():
    peticiones: list[httpx.Request] = []
    _proveedor(httpx.Response(200, json={"id": "x"}), peticiones).enviar(Mensaje("a@b.co", "s", "<p>h</p>"), "t")
    assert "attachments" not in json.loads(peticiones[0].content)


@pytest.mark.parametrize("respuesta, codigo", [
    (httpx.Response(500, json={"message": "ana@empresa.co falló"}), "resend_500"),
    (httpx.Response(429, json={"name": "rate_limit_exceeded"}), "resend_429"),
    (httpx.Response(409, json={"name": "invalid_idempotent_request"}), "resend_409"),
    (httpx.Response(200, text="no json"), "resend_respuesta_invalida"),
    (httpx.Response(200, json={"sin": "id"}), "resend_respuesta_invalida"),
    (httpx.ConnectError("ana@empresa.co sin red"), "resend_red"),
    (httpx.ReadTimeout("lento"), "resend_red"),
])
def test_los_errores_llevan_un_codigo_sin_datos_personales(respuesta, codigo):
    with pytest.raises(ErrorEnvio) as error:
        _proveedor(respuesta).enviar(MENSAJE, "t")
    assert error.value.codigo == codigo
    assert "ana@empresa.co" not in str(error.value)


# --- Correo del informe -----------------------------------------------------------------------
def _enlaces(mensaje: Mensaje) -> dict[str, str]:
    """Texto del botón → ruta del enlace."""
    import re
    return {texto.strip(): url for url, texto in re.findall(r'<a [^>]*href="([^"]+)"[^>]*>([^<]+)</a>', mensaje.html)}


def test_informe_lleva_el_pdf_adjunto_y_no_un_informe_en_linea():
    mensaje = correo_informe(_datos(), PDF)
    assert mensaje.para == "ana@empresa.co"
    assert mensaje.adjuntos[0].contenido == PDF and mensaje.adjuntos[0].nombre.endswith(".pdf")
    assert not [u for u in _enlaces(mensaje).values() if "informe" in u]


def test_informe_lleva_los_botones_firmados():
    enlaces = _enlaces(correo_informe(_datos(), PDF))
    assert set(enlaces) == {"Agendar", "No lo solicité / eliminar mis datos", "consultar, actualizar o eliminar",
                            "política de tratamiento de datos"}      # REQ-8.1: el canal va en cada correo
    token = enlaces["Agendar"].rsplit("/", 1)[1]
    assert enlaces["Agendar"].startswith("https://api.ejemplo.co/publico/agendar/")
    assert verificar(token, "agendar", AHORA) == ID
    eliminar = enlaces["No lo solicité / eliminar mis datos"]
    assert eliminar.startswith("https://api.ejemplo.co/publico/derechos/eliminar/")
    assert verificar(eliminar.rsplit("/", 1)[1], "eliminar", AHORA) == ID


def test_confirmar_suscripcion_solo_con_la_finalidad_2():
    assert "Confirmar suscripción" not in _enlaces(correo_informe(_datos(acepta_contenido=False), PDF))
    enlaces = _enlaces(correo_informe(_datos(acepta_contenido=True), PDF))
    assert verificar(enlaces["Confirmar suscripción"].rsplit("/", 1)[1], "contenido", AHORA) == ID


def test_no_pide_confirmar_si_ya_esta_suscrito():
    assert "Confirmar suscripción" not in _enlaces(correo_informe(_datos(acepta_contenido=True, contenido_confirmado=True), PDF))


def test_los_enlaces_vencen_a_los_30_dias_de_creado_el_diagnostico():
    token = _enlaces(correo_informe(_datos(), PDF))["Agendar"].rsplit("/", 1)[1]
    assert verificar(token, "agendar", AHORA + timedelta(days=29)) == ID
    with pytest.raises(EnlaceInvalido):
        verificar(token, "agendar", AHORA + timedelta(days=30))


def test_dos_armados_del_informe_son_identicos():
    """Con la misma clave de idempotencia y otro contenido, Resend responde 409."""
    assert correo_informe(_datos(), PDF) == correo_informe(_datos(), PDF)


@pytest.mark.parametrize("armar", [lambda d: correo_informe(d, PDF), correo_recordatorio])
def test_cada_correo_al_titular_trae_el_aviso_si_no_lo_solicito(armar):
    mensaje = armar(_datos())
    assert "si no lo solicitó" in mensaje.html.lower()
    assert "No lo solicité / eliminar mis datos" in _enlaces(mensaje)


def test_el_informe_no_trae_detener_envios():
    assert "Detener estos envíos" not in _enlaces(correo_informe(_datos(), PDF))


def test_el_recordatorio_trae_detener_envios_y_agendar():
    enlaces = _enlaces(correo_recordatorio(_datos()))
    assert verificar(enlaces["Detener estos envíos"].rsplit("/", 1)[1], "detener", AHORA) == ID
    assert "Agendar" in enlaces
    assert enlaces["Detener estos envíos"].startswith("https://api.ejemplo.co/publico/envios/detener/")


def test_el_nombre_se_escapa_en_el_unico_correo_que_lo_lleva():
    """T20: el correo al titular ya no lleva el nombre; el del administrador sí."""
    mensaje = correo_admin(_datos(nombre="<script>alert(1)</script>"))
    assert "<script>" not in mensaje.html and "&lt;script&gt;" in mensaje.html


def test_el_correo_al_titular_no_muestra_el_lead_score():
    html = correo_informe(_datos(), PDF).html
    assert ">64<" not in html and "lead" not in html.lower().replace("https://api.ejemplo.co", "")


def test_las_etiquetas_permiten_ubicar_el_rebote():
    assert correo_informe(_datos(), PDF).etiquetas == {"tipo": "enviar_informe", "diagnostico_id": ID}


# --- Notificación al administrador ------------------------------------------------------------
def test_la_notificacion_lleva_lo_que_pide_req_7_2():
    mensaje = correo_admin(_datos())
    assert mensaje.para == "admin@ejemplo.co"
    for dato in ("Ana Ruiz", "Empresa SAS", "Salud", "37", "64", "Profesional", "Sin agendar"):
        assert dato in mensaje.html


def test_la_notificacion_no_lleva_enlaces_firmados_del_titular():
    assert _enlaces(correo_admin(_datos())) == {}


def test_el_aviso_de_informe_no_entregado_se_distingue():
    mensaje = correo_admin(_datos(), motivo="informe_no_entregado")
    assert "no se entregó" in mensaje.asunto.lower() and "no se entregó" in mensaje.html.lower()
    assert "Empresa SAS" in mensaje.html
    assert "no se entregó" not in correo_admin(_datos()).asunto.lower()


def test_el_asunto_no_admite_saltos_de_linea():
    assert "\n" not in correo_admin(_datos(organizacion="Empresa\nBcc: x@y.co")).asunto


# --- Rutas ------------------------------------------------------------------------------------
class RepoFalso:
    def __init__(self):
        self.detenidos: list[str] = []
        self.rebotes: list[str] = []

    def detener_envios(self, diagnostico_id: str) -> None:
        self.detenidos.append(diagnostico_id)

    def marcar_rebote(self, diagnostico_id: str) -> None:
        self.rebotes.append(diagnostico_id)


@pytest.fixture
def repo() -> RepoFalso:
    return RepoFalso()


@pytest.fixture
def cliente(repo) -> TestClient:
    aplicacion = crear_app(habilitar_consola=False)
    aplicacion.dependency_overrides[publico.obtener_repositorio] = lambda: repo
    return TestClient(aplicacion)


def _token(proposito: str = "detener", expira: datetime | None = None) -> str:
    return firmar(proposito, ID, expira or datetime.now(timezone.utc) + timedelta(days=1))


def test_get_de_detener_muestra_la_pagina_y_no_cambia_nada(cliente, repo):
    respuesta = cliente.get(f"/publico/envios/detener/{_token()}")
    assert respuesta.status_code == 200 and "<form" in respuesta.text and 'method="post"' in respuesta.text
    assert repo.detenidos == []


def test_get_de_detener_no_se_indexa_ni_se_guarda(cliente):
    cabeceras = cliente.get(f"/publico/envios/detener/{_token()}").headers
    assert "noindex" in cabeceras["x-robots-tag"]
    assert cabeceras["cache-control"] == "no-store" and cabeceras["referrer-policy"] == "no-referrer"


def test_post_de_detener_detiene_los_envios(cliente, repo):
    respuesta = cliente.post(f"/publico/envios/detener/{_token()}")
    assert respuesta.status_code == 200 and repo.detenidos == [ID]
    assert "<form" not in respuesta.text


@pytest.mark.parametrize("metodo", ["get", "post"])
def test_enlace_alterado_vencido_o_de_otro_proposito_se_rechaza(cliente, repo, metodo):
    vencido = _token(expira=datetime.now(timezone.utc) - timedelta(seconds=5))
    for token in ("no-valido", _alterar_carga(_token()), vencido, _token("agendar")):
        respuesta = getattr(cliente, metodo)(f"/publico/envios/detener/{token}")
        assert respuesta.status_code == 400 and "<form" not in respuesta.text
    assert repo.detenidos == []


def _evento(tipo: str = "email.bounced", etiquetas: dict | None = None) -> bytes:
    return json.dumps({"type": tipo, "data": {"email_id": "e-1", "tags": {"tipo": "enviar_informe", "diagnostico_id": ID}
                                              if etiquetas is None else etiquetas}}).encode()


def _firmar_evento(cuerpo: bytes, secreto: str = "whsec_c2VjcmV0bw==", marca: int | None = None) -> dict:
    import hashlib
    import hmac
    import time
    marca = int(time.time()) if marca is None else marca
    clave = base64.b64decode(secreto.split("_", 1)[1])
    firma = base64.b64encode(hmac.new(clave, f"msg_1.{marca}.".encode() + cuerpo, hashlib.sha256).digest()).decode()
    return {"svix-id": "msg_1", "svix-timestamp": str(marca), "svix-signature": f"v1,{firma}"}


@pytest.fixture
def con_secreto(monkeypatch):
    monkeypatch.setattr(config, "resend_webhook_secret", "whsec_c2VjcmV0bw==")


def test_rebote_firmado_marca_el_diagnostico(cliente, repo, con_secreto):
    cuerpo = _evento()
    assert cliente.post("/publico/correo/webhook", content=cuerpo, headers=_firmar_evento(cuerpo)).status_code == 200
    assert repo.rebotes == [ID]


def test_firma_invalida_responde_401(cliente, repo, con_secreto):
    cuerpo = _evento()
    cabeceras = _firmar_evento(cuerpo, secreto="whsec_b3Rybw==")
    assert cliente.post("/publico/correo/webhook", content=cuerpo, headers=cabeceras).status_code == 401
    assert repo.rebotes == []


def test_cuerpo_alterado_responde_401(cliente, repo, con_secreto):
    cabeceras = _firmar_evento(_evento())
    assert cliente.post("/publico/correo/webhook", content=_evento("email.failed"), headers=cabeceras).status_code == 401


def test_sin_cabeceras_responde_401(cliente, repo, con_secreto):
    assert cliente.post("/publico/correo/webhook", content=_evento()).status_code == 401


def test_sin_secreto_configurado_responde_401(cliente, repo, monkeypatch):
    monkeypatch.setattr(config, "resend_webhook_secret", "")
    cuerpo = _evento()
    assert cliente.post("/publico/correo/webhook", content=cuerpo, headers=_firmar_evento(cuerpo)).status_code == 401


def test_un_correo_fallido_tambien_cuenta(cliente, repo, con_secreto):
    cuerpo = _evento("email.failed")
    cliente.post("/publico/correo/webhook", content=cuerpo, headers=_firmar_evento(cuerpo))
    assert repo.rebotes == [ID]


@pytest.mark.parametrize("cuerpo", [
    _evento("email.delivered"), _evento("email.opened"), _evento("email.delivery_delayed"),
    _evento(etiquetas={"tipo": "notificar_admin", "diagnostico_id": ID}),
    _evento(etiquetas={"tipo": "recordatorio", "diagnostico_id": ID}),
    _evento(etiquetas={"tipo": "enviar_informe", "diagnostico_id": "no-uuid"}),
    _evento(etiquetas={}), b"no es json", b"[]", b'{"type":"email.bounced","data":"x"}', b'{"type":"email.bounced","data":{"tags":[]}}',
])
def test_otros_eventos_se_aceptan_sin_marcar_nada(cliente, repo, con_secreto, cuerpo):
    """Un error aquí haría que Resend reintente y termine por desactivar el webhook."""
    assert cliente.post("/publico/correo/webhook", content=cuerpo, headers=_firmar_evento(cuerpo)).status_code == 200
    assert repo.rebotes == []


# --- Configuración ----------------------------------------------------------------------------
@pytest.mark.parametrize("variable, campo", [("RESEND_API_KEY", "resend_api_key"), ("RESEND_WEBHOOK_SECRET", "resend_webhook_secret"),
                                             ("ADMIN_CORREO", "admin_correo"), ("ENLACES_SECRETO", "enlaces_secreto")])
def test_los_secretos_usan_los_nombres_del_plan(monkeypatch, variable, campo):
    monkeypatch.setenv(variable, "valor")
    assert getattr(Configuracion(_env_file=None), campo) == "valor"


def test_por_defecto_el_worker_no_corre_y_el_remitente_es_el_de_d4(monkeypatch):
    monkeypatch.delenv("ALIX_WORKER_ACTIVO", raising=False)
    monkeypatch.delenv("ALIX_CORREO_REMITENTE", raising=False)
    valores = Configuracion(_env_file=None)
    assert valores.alix_worker_activo is False
    assert "diagnostico@jherz.tech" in valores.alix_correo_remitente
