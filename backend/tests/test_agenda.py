"""Agenda (webhook de Cal.com) y recordatorio único (spec 001, T11, REQ-6.2, 6.3). Sin BD."""
import hashlib
import hmac
import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from app.api import publico
from app.config import config
from app.diagnostico.motor import diagnosticar
from app.main import crear_app
from app.notificaciones.worker import ProgramadorDiario, Servicios, procesar_pendientes
from app.seguridad.firma import firma_valida

SECRETO = "whsec_prueba"
DIAGNOSTICO = str(uuid.uuid4())
CASO = yaml.safe_load((Path(__file__).parents[2] / "evals/casos/empresa_ficticia_01.yaml").read_text(encoding="utf-8"))


def _evento(tipo="BOOKING_CREATED", diagnostico_id=DIAGNOSTICO, **payload) -> bytes:
    datos = {"uid": "cal-123", "startTime": "2026-12-05T15:00:00Z",
             "metadata": {"diagnostico_id": diagnostico_id},
             "attendees": [{"email": "ana@ejemplo.co", "name": "Ana"}], **payload}
    return json.dumps({"triggerEvent": tipo, "payload": datos}).encode()


def _firma(cuerpo: bytes, secreto=SECRETO) -> str:
    return hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()


class RepoAgenda:
    def __init__(self, existe=True):
        self.existe, self.llamadas = existe, []

    def registrar_agenda(self, *args):
        self.llamadas.append(args)
        return self.existe


@pytest.fixture
def entorno(monkeypatch):
    monkeypatch.setattr(config, "cal_webhook_secret", SECRETO)
    app = crear_app(habilitar_consola=False)
    repo = RepoAgenda()
    app.dependency_overrides[publico.obtener_repo] = lambda: repo
    cliente = TestClient(app)

    def post(cuerpo: bytes, firma: str | None = "auto"):
        encabezados = {"Content-Type": "application/json"}
        if firma:
            encabezados["X-Cal-Signature-256"] = _firma(cuerpo) if firma == "auto" else firma
        return cliente.post("/publico/agenda/webhook", content=cuerpo, headers=encabezados)
    return {"repo": repo, "post": post}


# --- Firma -----------------------------------------------------------------------------------
def test_firma_invalida_401(entorno):
    cuerpo = _evento()
    assert entorno["post"](cuerpo, firma=_firma(cuerpo, "otro-secreto")).status_code == 401
    assert entorno["post"](cuerpo, firma=None).status_code == 401
    assert entorno["post"](cuerpo + b" ", firma=_firma(cuerpo)).status_code == 401    # cuerpo alterado
    assert not entorno["repo"].llamadas


def test_sin_secreto_configurado_falla_cerrada(entorno, monkeypatch):
    monkeypatch.setattr(config, "cal_webhook_secret", "")
    assert entorno["post"](_evento()).status_code == 401


def test_firma_valida_acepta_prefijo_sha256():
    cuerpo = b"{}"
    assert firma_valida(cuerpo, "sha256=" + _firma(cuerpo), SECRETO)
    assert not firma_valida(cuerpo, _firma(cuerpo), "")


# --- Asociación de la cita ---------------------------------------------------------------------
def test_cita_creada_se_asocia_al_diagnostico(entorno):
    r = entorno["post"](_evento())
    assert r.status_code == 200 and r.json() == {"asociada": True}
    diagnostico_id, referencia, inicio, estado_cita, estado_agenda = entorno["repo"].llamadas[0]
    assert (diagnostico_id, referencia) == (DIAGNOSTICO, "cal-123")
    assert inicio == datetime(2026, 12, 5, 15, tzinfo=timezone.utc)
    assert (estado_cita, estado_agenda) == ("agendada", "agendada")


@pytest.mark.parametrize("tipo, estado", [("BOOKING_CANCELLED", "cancelada"), ("BOOKING_RESCHEDULED", "agendada"),
                                          ("MEETING_ENDED", "realizada")])
def test_otros_eventos_actualizan_el_estado(entorno, tipo, estado):
    entorno["post"](_evento(tipo))
    assert entorno["repo"].llamadas[0][3:] == (estado, estado)


def test_no_guarda_datos_de_los_asistentes(entorno):
    entorno["post"](_evento())
    assert "ana@ejemplo.co" not in repr(entorno["repo"].llamadas)


@pytest.mark.parametrize("cuerpo", [_evento(diagnostico_id="no-es-uuid"), _evento(diagnostico_id=None),
                                    b"no es json", _evento(startTime="ayer")])
def test_evento_sin_diagnostico_valido_responde_200_sin_asociar(entorno, cuerpo):
    r = entorno["post"](cuerpo)
    assert r.status_code == 200 and r.json()["asociada"] is False
    assert not entorno["repo"].llamadas


def test_evento_desconocido_se_ignora(entorno):
    r = entorno["post"](_evento("BOOKING_REQUESTED"))
    assert r.json() == {"asociada": False, "motivo": "evento ignorado"}


def test_diagnostico_inexistente(entorno):
    entorno["repo"].existe = False
    assert entorno["post"](_evento()).json() == {"asociada": False}


# --- Programador diario (reloj inyectado) ----------------------------------------------------------
def test_programador_dispara_una_vez_por_dia_desde_la_hora():
    p = ProgramadorDiario(hora_utc=14)
    dia = lambda d, h: datetime(2026, 12, d, h, tzinfo=timezone.utc)
    assert [p.toca(dia(1, 13)), p.toca(dia(1, 14)), p.toca(dia(1, 15)), p.toca(dia(1, 23))] == [False, True, False, False]
    assert [p.toca(dia(2, 9)), p.toca(dia(2, 14)), p.toca(dia(3, 20))] == [False, True, True]


# --- Envío del recordatorio ----------------------------------------------------------------------------
class _Outbox:
    def __init__(self, datos):
        self.datos, self.pendiente = datos, True

    def datos_diagnostico(self, _):
        return self.datos

    @contextmanager
    def siguiente_trabajo(self):
        if not self.pendiente:
            yield None
            return
        self.pendiente = False
        yield type("T", (), {"id": 1, "tipo": "recordatorio", "payload": {"diagnostico_id": "x"}, "intentos": 0,
                             "hecho": lambda s: None, "reintentar": lambda s, e, t: None, "fallar": lambda s, e: None})()


class _Proveedor:
    def __init__(self):
        self.enviados = []

    def enviar(self, c):
        self.enviados.append(c)
        return "id"


def _datos(**cambios):
    return {"id": uuid.uuid4(), "resultado": diagnosticar(CASO["encuesta"]), "correo": "ana@ejemplo.co",
            "nombre": "Ana", "estado_agenda": "sin_agendar", "suprimido": None, **cambios}


@pytest.mark.parametrize("cambios, sale", [({}, True), ({"estado_agenda": "agendada"}, False),
                                           ({"suprimido": datetime(2026, 12, 2, tzinfo=timezone.utc)}, False)])
def test_recordatorio_se_revisa_al_enviar(cambios, sale):
    p = _Proveedor()
    procesar_pendientes(_Outbox(_datos(**cambios)), Servicios(p, generar_pdf=lambda d: b""))
    assert bool(p.enviados) is sale
    if sale:
        assert "único recordatorio" in p.enviados[0].texto and "suprimir" in p.enviados[0].texto
