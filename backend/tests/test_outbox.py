"""Outbox, correo y avisos al administrador (spec 001, T10). Sin BD: outbox en memoria con reloj."""
import base64
import io
import json
import urllib.error
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from app.config import config
from app.diagnostico.motor import diagnosticar
from app.notificaciones import correo as modulo_correo
from app.notificaciones import mensajes
from app.notificaciones.correo import ErrorEnvio, Resend
from app.notificaciones.worker import ESPERAS_MIN, Servicios, procesar_pendientes

CASO = yaml.safe_load((Path(__file__).parents[2] / "evals/casos/empresa_ficticia_01.yaml").read_text(encoding="utf-8"))
INICIO = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)


def _datos(**cambios) -> dict:
    return {"id": uuid.UUID(int=1), "respuestas": CASO["encuesta"], "resultado": diagnosticar(CASO["encuesta"]),
            "indice": 21, "nivel": 1, "sector": "Comercio y distribución", "lead_score": 92,
            "estado_informe": "pendiente", "estado_agenda": "sin_agendar", "creado": INICIO,
            "correo": "ana@ejemplo.co", "nombre": "Ana Prueba", "organizacion": "Distribuidora Andina",
            "cargo": "Gerente", "ciudad": "Barranquilla", "telefono": None, "suprimido": None, **cambios}


class OutboxEnMemoria:
    def __init__(self, datos: dict):
        self.ahora = INICIO
        self.datos = datos
        self.trabajos = []

    def encolar(self, tipo, payload):
        self.trabajos.append({"id": len(self.trabajos) + 1, "tipo": tipo, "payload": payload, "estado": "pendiente",
                              "intentos": 0, "proximo_intento": self.ahora, "ultimo_error": None})

    def datos_diagnostico(self, diagnostico_id):
        return self.datos if str(diagnostico_id) == str(self.datos["id"]) else None

    @contextmanager
    def siguiente_trabajo(self):
        vencidos = sorted((t for t in self.trabajos if t["estado"] == "pendiente" and t["proximo_intento"] <= self.ahora),
                          key=lambda t: (t["proximo_intento"], t["id"]))
        yield TrabajoEnMemoria(self, vencidos[0]) if vencidos else None

    def de_tipo(self, tipo):
        return [t for t in self.trabajos if t["tipo"] == tipo]


class TrabajoEnMemoria:
    def __init__(self, outbox, fila):
        self.o, self.f = outbox, fila
        self.id, self.tipo, self.payload, self.intentos = fila["id"], fila["tipo"], fila["payload"], fila["intentos"]

    def hecho(self):
        self.f.update(estado="hecho", intentos=self.intentos + 1, ultimo_error=None)

    def reintentar(self, error, espera_s):
        self.f.update(intentos=self.intentos + 1, ultimo_error=error,
                      proximo_intento=self.o.ahora + timedelta(seconds=espera_s))

    def fallar(self, error):
        self.f.update(estado="fallido", intentos=self.intentos + 1, ultimo_error=error)

    def marcar_informe(self, diagnostico_id, estado):
        self.o.datos["estado_informe"] = estado

    def encolar(self, tipo, payload):
        self.o.encolar(tipo, payload)


class ProveedorFalso:
    def __init__(self, falla_para: set[str] = frozenset()):
        self.falla_para, self.enviados = falla_para, []

    def enviar(self, c):
        if c.para in self.falla_para:
            raise ErrorEnvio("Resend respondió HTTP 503")
        self.enviados.append(c)
        return "id-falso"


@pytest.fixture(autouse=True)
def admin(monkeypatch):
    monkeypatch.setattr(config, "admin_correo", "admin@jherz.tech")
    monkeypatch.setattr(config, "alix_url_agenda", "https://cal.com/jherz/devolucion")


def _registro(datos=None):
    o = OutboxEnMemoria(datos or _datos())
    o.encolar("enviar_informe", {"diagnostico_id": str(o.datos["id"])})
    o.encolar("notificar_admin", {"diagnostico_id": str(o.datos["id"])})
    return o


def _servicios(proveedor):
    return Servicios(proveedor, generar_pdf=lambda datos: b"%PDF-falso")


# --- Camino feliz --------------------------------------------------------------------------
def test_envia_informe_con_pdf_y_avisa_al_admin():
    o, p = _registro(), ProveedorFalso()
    assert procesar_pendientes(o, _servicios(p)) == 2
    informe, aviso = p.enviados
    assert informe.para == "ana@ejemplo.co" and informe.adjuntos == [(mensajes.NOMBRE_PDF, b"%PDF-falso")]
    assert aviso.para == "admin@jherz.tech"
    assert o.datos["estado_informe"] == "entregado"
    assert all(t["estado"] == "hecho" for t in o.trabajos)


def test_aviso_admin_trae_lo_que_pide_req_7_2():
    aviso = mensajes.aviso_admin(_datos())
    for dato in ("Ana Prueba", "Distribuidora Andina", "Comercio y distribución", "21/100", "92",
                 "Profesional", "sin_agendar"):
        assert dato in aviso.texto and dato in aviso.html


def test_correo_al_prospecto_trae_agenda_y_canal_de_derechos():
    c = mensajes.informe(_datos(), b"%PDF")
    assert "metadata[diagnostico_id]=" in c.html and "datos@jherz.tech" in c.html
    assert "suprimir" in c.texto and "orientativas" in c.html


def test_datos_del_prospecto_se_escapan_en_los_correos():
    datos = _datos(nombre="<script>x</script>", organizacion="<b>Org</b>")
    assert "<script>x" not in mensajes.informe(datos, b"%PDF").html
    assert "<b>Org</b>" not in mensajes.aviso_admin(datos).html


def test_titular_suprimido_no_recibe_informe():
    o, p = _registro(_datos(suprimido=INICIO)), ProveedorFalso()
    procesar_pendientes(o, _servicios(p))
    assert all(c.para != "ana@ejemplo.co" for c in p.enviados)


# --- Reintentos (REQ-5.4) ------------------------------------------------------------------
def test_tres_reintentos_crecientes_y_luego_no_entregado_con_aviso():
    o, p = _registro(), ProveedorFalso(falla_para={"ana@ejemplo.co"})
    s = _servicios(p)
    procesar_pendientes(o, s)                                     # intento 1 falla; aviso de registro sale
    informe = o.de_tipo("enviar_informe")[0]
    esperas = []
    for _ in ESPERAS_MIN:                                         # intentos 2, 3 y 4
        espera = informe["proximo_intento"] - o.ahora
        esperas.append(espera)
        o.ahora += espera - timedelta(seconds=1)
        assert procesar_pendientes(o, s) == 0                     # aún no vence: no se reintenta antes
        o.ahora += timedelta(seconds=1)
        procesar_pendientes(o, s)
    assert esperas == [timedelta(minutes=m) for m in (1, 5, 15)]   # espera creciente
    assert informe["estado"] == "fallido" and informe["intentos"] == 4
    assert informe["ultimo_error"] == "Resend respondió HTTP 503"
    assert o.datos["estado_informe"] == "informe_no_entregado"
    avisos = [c for c in p.enviados if c.para == "admin@jherz.tech"]
    assert len(avisos) == 2 and "No se pudo entregar el informe" in avisos[1].asunto


def test_falla_inesperada_tambien_se_reintenta_sin_filtrar_datos():
    o = _registro()
    s = Servicios(ProveedorFalso(), generar_pdf=lambda d: (_ for _ in ()).throw(RuntimeError("ana@ejemplo.co")))
    procesar_pendientes(o, s)
    informe = o.de_tipo("enviar_informe")[0]
    assert informe["estado"] == "pendiente" and informe["intentos"] == 1
    assert informe["ultimo_error"] == "RuntimeError"              # sin el mensaje (podría traer el correo)


# --- Cliente de Resend (sin red) -------------------------------------------------------------
class _Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_resend_arma_la_peticion(monkeypatch):
    capturada = {}

    def urlopen(peticion, timeout):
        capturada["peticion"] = peticion
        return _Respuesta(b'{"id": "re_123"}')
    monkeypatch.setattr(modulo_correo.urllib.request, "urlopen", urlopen)
    c = mensajes.informe(_datos(), b"%PDF-1.7")
    assert Resend(api_key="re_prueba", remitente="JHERZ.TECH <diagnostico@jherz.tech>").enviar(c) == "re_123"
    p = capturada["peticion"]
    cuerpo = json.loads(p.data)
    assert p.get_header("Authorization") == "Bearer re_prueba"
    assert cuerpo["from"] == "JHERZ.TECH <diagnostico@jherz.tech>" and cuerpo["to"] == ["ana@ejemplo.co"]
    assert base64.b64decode(cuerpo["attachments"][0]["content"]) == b"%PDF-1.7"


def test_resend_error_http_sin_datos_personales(monkeypatch):
    def urlopen(peticion, timeout):
        raise urllib.error.HTTPError(peticion.full_url, 422, "ana@ejemplo.co no es válido", {}, None)
    monkeypatch.setattr(modulo_correo.urllib.request, "urlopen", urlopen)
    with pytest.raises(ErrorEnvio) as e:
        Resend(api_key="re_prueba").enviar(mensajes.informe(_datos(), b"%PDF"))
    assert str(e.value) == "Resend respondió HTTP 422"


def test_resend_sin_clave_falla():
    with pytest.raises(ErrorEnvio):
        Resend(api_key="").enviar(mensajes.informe(_datos(), b"%PDF"))


# --- Derechos del titular (T14) --------------------------------------------------------------
SOLICITUD = {"id": uuid.UUID("abcdef12-0000-0000-0000-000000000000"), "correo": "ana@ejemplo.co",
             "tipo": "supresion", "detalle": "Borren todo, mi cédula es 123", "estado": "pendiente", "creado": INICIO}


class OutboxConSolicitud(OutboxEnMemoria):
    def solicitud_titular(self, solicitud_id):
        return SOLICITUD if str(solicitud_id) == str(SOLICITUD["id"]) else None


def test_acuse_al_titular_y_aviso_al_admin():
    o = OutboxConSolicitud(_datos())
    o.encolar("acuse_derechos", {"solicitud_id": str(SOLICITUD["id"])})
    o.encolar("aviso_derechos", {"solicitud_id": str(SOLICITUD["id"])})
    p = ProveedorFalso()
    assert procesar_pendientes(o, _servicios(p)) == 2
    acuse, aviso = p.enviados
    assert acuse.para == "ana@ejemplo.co" and "supresión" in acuse.asunto
    assert "ABCDEF12" in acuse.texto and "15 días hábiles" in acuse.texto and "Ley 1581" in acuse.texto
    assert "cédula" not in acuse.html and "cédula" not in acuse.texto          # no repite el detalle
    assert aviso.para == "admin@jherz.tech" and "/admin/derechos" in aviso.texto
    assert "ana@ejemplo.co" not in aviso.texto + aviso.html and "cédula" not in aviso.texto
    assert all(t["estado"] == "hecho" for t in o.trabajos)


def test_plazos_por_tipo_de_solicitud():
    assert "10 días hábiles" in mensajes.acuse_derechos({**SOLICITUD, "tipo": "consulta"}).texto
    assert "actualización" in mensajes.acuse_derechos({**SOLICITUD, "tipo": "actualizacion"}).asunto


def test_solicitud_inexistente_no_envia_nada():
    o = OutboxConSolicitud(_datos())
    o.encolar("acuse_derechos", {"solicitud_id": str(uuid.uuid4())})
    p = ProveedorFalso()
    procesar_pendientes(o, _servicios(p))
    assert p.enviados == [] and o.trabajos[0]["estado"] == "hecho"
