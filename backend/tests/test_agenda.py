"""T11: enlace de agendar, webhook de Cal.com y tarea diaria, con repositorio falso (REQ-5.10, 6.1-6.4)."""
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.api import publico
from app.config import config
from app.main import crear_app
from app.notificaciones.worker import TareaDiaria
from app.seguridad.enlaces import firmar
from app.seguridad.webhook_cal import firma_valida

ID = "11111111-1111-1111-1111-111111111111"
SECRETO = "secreto-de-cal"


class RepoFalso:
    def __init__(self):
        self.llamadas: list[tuple] = []
        self.titular: dict | None = {"nombre": "Ana Ruiz & Cía", "correo": "ana+x@empresa.co"}

    def confirmar_agenda(self, diagnostico_id):
        self.llamadas.append(("confirmar", diagnostico_id))
        return self.titular

    def registrar_cita(self, diagnostico_id, uid, inicio):
        self.llamadas.append(("crear", diagnostico_id, uid, inicio))

    def reprogramar_cita(self, diagnostico_id, uid, uid_anterior, inicio):
        self.llamadas.append(("reprogramar", diagnostico_id, uid, uid_anterior, inicio))

    def cancelar_cita(self, uid):
        self.llamadas.append(("cancelar", uid))


@pytest.fixture(autouse=True)
def _configuracion(monkeypatch):
    monkeypatch.setattr(config, "enlaces_secreto", "secreto")
    monkeypatch.setattr(config, "cal_webhook_secret", SECRETO)
    monkeypatch.setattr(config, "alix_url_agenda", "https://cal.com/jherz/devolucion")


@pytest.fixture
def repo():
    return RepoFalso()


@pytest.fixture
def cliente(repo):
    aplicacion = crear_app(habilitar_consola=False)
    aplicacion.dependency_overrides[publico.obtener_repositorio] = lambda: repo
    return TestClient(aplicacion, follow_redirects=False)


def _token(proposito: str = "agendar", expira: datetime | None = None) -> str:
    return firmar(proposito, ID, expira or datetime.now(timezone.utc) + timedelta(days=1))


def _firma(cuerpo: bytes, secreto: str = SECRETO) -> str:
    return hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()


def _webhook(cliente, evento: dict, firma: str | None = None):
    cuerpo = json.dumps(evento).encode()
    return cliente.post("/publico/agenda/webhook", content=cuerpo, headers={"X-Cal-Signature-256": firma or _firma(cuerpo)})


def _creada(**campos) -> dict:
    return {"triggerEvent": "BOOKING_CREATED", "createdAt": "2026-11-05T10:00:00Z",
            "payload": {"uid": "cal-1", "startTime": "2026-11-10T15:00:00Z", "metadata": {"diagnostico_id": ID}, **campos}}


# --- Enlace de agendar ---------------------------------------------------------------------------
def test_el_get_solo_muestra_la_pagina(cliente, repo):
    respuesta = cliente.get(f"/publico/agendar/{_token()}")
    assert respuesta.status_code == 200 and 'method="post"' in respuesta.text and "Confirmar y agendar" in respuesta.text
    assert respuesta.headers["cache-control"] == "no-store" and repo.llamadas == []


@pytest.mark.parametrize("metodo", ["get", "post"])
def test_enlace_alterado_vencido_o_de_otro_proposito_se_rechaza(cliente, repo, metodo):
    vencido = _token(expira=datetime.now(timezone.utc) - timedelta(seconds=5))
    for token in ("no-valido", vencido, _token("detener")):
        assert getattr(cliente, metodo)(f"/publico/agendar/{token}").status_code == 400
    assert repo.llamadas == []


def test_el_post_confirma_y_redirige_con_los_datos_prellenados_y_codificados(cliente, repo):
    respuesta = cliente.post(f"/publico/agendar/{_token()}")
    assert respuesta.status_code == 303 and repo.llamadas == [("confirmar", ID)]
    url = urlsplit(respuesta.headers["location"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == "https://cal.com/jherz/devolucion"
    assert parse_qs(url.query) == {"name": ["Ana Ruiz & Cía"], "email": ["ana+x@empresa.co"], "metadata[diagnostico_id]": [ID]}


def test_la_redireccion_no_se_guarda_ni_filtra_el_token(cliente):
    cabeceras = cliente.post(f"/publico/agendar/{_token()}").headers
    assert cabeceras["cache-control"] == "no-store" and cabeceras["referrer-policy"] == "no-referrer"


def test_una_url_de_agenda_con_consulta_conserva_sus_parametros(cliente, monkeypatch):
    monkeypatch.setattr(config, "alix_url_agenda", "https://cal.com/jherz/devolucion?duration=30")
    consulta = parse_qs(urlsplit(cliente.post(f"/publico/agendar/{_token()}").headers["location"]).query)
    assert consulta["duration"] == ["30"] and consulta["metadata[diagnostico_id]"] == [ID]


def test_sin_url_de_agenda_confirma_y_lo_explica_sin_redirigir(cliente, repo, monkeypatch):
    monkeypatch.setattr(config, "alix_url_agenda", "")
    respuesta = cliente.post(f"/publico/agendar/{_token()}")
    assert respuesta.status_code == 200 and "location" not in respuesta.headers and repo.llamadas == [("confirmar", ID)]


def test_sin_titular_no_redirige(cliente, repo):
    repo.titular = None
    respuesta = cliente.post(f"/publico/agendar/{_token()}")
    assert respuesta.status_code == 200 and "location" not in respuesta.headers and "no está disponible" in respuesta.text


# --- Firma del webhook ----------------------------------------------------------------------------
def test_la_firma_correcta_pasa():
    assert firma_valida(b"cuerpo", _firma(b"cuerpo"), SECRETO)


@pytest.mark.parametrize("firma, secreto", [("", SECRETO), (None, SECRETO), ("abc", SECRETO), (_firma(b"otro"), SECRETO),
                                            (_firma(b"cuerpo", "otro"), SECRETO), (_firma(b"cuerpo", ""), ""), ("ñ", SECRETO)])
def test_las_firmas_invalidas_no_pasan(firma, secreto):
    assert not firma_valida(b"cuerpo", firma, secreto)


def test_firma_invalida_da_401_y_no_hace_nada(cliente, repo):
    assert _webhook(cliente, _creada(), firma="0" * 64).status_code == 401
    assert repo.llamadas == []


def test_sin_cabecera_da_401(cliente, repo):
    assert cliente.post("/publico/agenda/webhook", json=_creada()).status_code == 401 and repo.llamadas == []


def test_sin_secreto_configurado_da_401(cliente, repo, monkeypatch):
    monkeypatch.setattr(config, "cal_webhook_secret", "")
    assert _webhook(cliente, _creada()).status_code == 401 and repo.llamadas == []


# --- Eventos ---------------------------------------------------------------------------------------
def test_una_cita_nueva_se_asocia_al_diagnostico(cliente, repo):
    assert _webhook(cliente, _creada()).status_code == 200
    assert repo.llamadas == [("crear", ID, "cal-1", datetime(2026, 11, 10, 15, 0, tzinfo=timezone.utc))]


def test_una_reprogramacion_enlaza_la_cita_anterior(cliente, repo):
    evento = {"triggerEvent": "BOOKING_RESCHEDULED", "payload": {
        "uid": "cal-2", "rescheduleUid": "cal-1", "startTime": "2026-11-12T15:00:00Z", "metadata": {"diagnostico_id": ID}}}
    assert _webhook(cliente, evento).status_code == 200
    assert repo.llamadas == [("reprogramar", ID, "cal-2", "cal-1", datetime(2026, 11, 12, 15, 0, tzinfo=timezone.utc))]


def test_una_reprogramacion_sin_metadatos_se_ubica_por_la_cita_anterior(cliente, repo):
    evento = {"triggerEvent": "BOOKING_RESCHEDULED", "payload": {"uid": "cal-2", "rescheduleUid": "cal-1", "startTime": "2026-11-12T15:00:00Z"}}
    assert _webhook(cliente, evento).status_code == 200
    assert repo.llamadas[0][:4] == ("reprogramar", None, "cal-2", "cal-1")


def test_una_cancelacion_se_ubica_por_la_cita(cliente, repo):
    assert _webhook(cliente, {"triggerEvent": "BOOKING_CANCELLED", "payload": {"uid": "cal-1"}}).status_code == 200
    assert repo.llamadas == [("cancelar", "cal-1")]


@pytest.mark.parametrize("evento", [
    {"triggerEvent": "PING"},
    {"triggerEvent": "MEETING_ENDED", "payload": {"uid": "cal-1"}},
    _creada(metadata={}),
    _creada(metadata=None),
    _creada(metadata={"diagnostico_id": "no-es-uuid"}),
    _creada(uid=None),
    {"triggerEvent": "BOOKING_CREATED", "payload": "no-es-objeto"},
    {"triggerEvent": "BOOKING_CANCELLED", "payload": {}},
    [],
])
def test_lo_que_no_se_puede_asociar_se_ignora_sin_error_para_que_no_reintente(cliente, repo, evento):
    assert _webhook(cliente, evento).status_code == 200
    assert repo.llamadas == []


def test_un_cuerpo_firmado_que_no_es_json_se_ignora(cliente, repo):
    cuerpo = b"{no"
    assert cliente.post("/publico/agenda/webhook", content=cuerpo, headers={"X-Cal-Signature-256": _firma(cuerpo)}).status_code == 200
    assert repo.llamadas == []


def test_una_fecha_ilegible_no_pierde_la_cita(cliente, repo):
    assert _webhook(cliente, _creada(startTime="ayer")).status_code == 200
    assert repo.llamadas == [("crear", ID, "cal-1", None)]


# --- Tarea diaria con reloj inyectado -----------------------------------------------------------------
class Reloj:
    def __init__(self, ahora: datetime):
        self.ahora = ahora

    def __call__(self) -> datetime:
        return self.ahora


def test_la_tarea_corre_una_vez_por_dia_colombiano():
    corridas = []
    reloj = Reloj(datetime(2026, 11, 5, 12, 0, tzinfo=timezone.utc))
    tarea = TareaDiaria(corridas.append, reloj)
    tarea.correr_si_toca()
    tarea.correr_si_toca()
    assert corridas == [reloj.ahora]
    reloj.ahora = datetime(2026, 11, 6, 4, 59, tzinfo=timezone.utc)     # 23:59 del mismo día en Colombia
    tarea.correr_si_toca()
    assert len(corridas) == 1
    reloj.ahora = datetime(2026, 11, 6, 5, 0, tzinfo=timezone.utc)      # ya es otro día
    tarea.correr_si_toca()
    assert len(corridas) == 2


def test_si_la_tarea_falla_se_reintenta_y_el_error_no_se_traga():
    intentos = []

    def falla_una_vez(ahora):
        intentos.append(ahora)
        if len(intentos) == 1:
            raise RuntimeError("base caída")

    tarea = TareaDiaria(falla_una_vez, Reloj(datetime(2026, 11, 5, tzinfo=timezone.utc)))
    with pytest.raises(RuntimeError):
        tarea.correr_si_toca()
    tarea.correr_si_toca()
    tarea.correr_si_toca()
    assert len(intentos) == 2
