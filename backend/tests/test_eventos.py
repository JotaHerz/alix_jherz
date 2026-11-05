"""T12: POST /publico/eventos con repositorio falso (REQ-9.1, 9.2; plan §6)."""
import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.api import publico
from app.encuesta.puntuacion import encuesta_publica
from app.main import crear_app
from app.seguridad.limite import LimitadorPorIP

SESION = str(uuid.uuid4())
TITULO = encuesta_publica()["secciones"][1]["titulo"]


class RepoFalso:
    def __init__(self):
        self.eventos: list[tuple] = []

    def registrar_evento(self, tipo, sesion, seccion):
        self.eventos.append((tipo, sesion, seccion))


@pytest.fixture
def repo():
    return RepoFalso()


@pytest.fixture
def limitador():
    return LimitadorPorIP(120, 3600)


@pytest.fixture
def cliente(repo, limitador):
    aplicacion = crear_app(habilitar_consola=False)
    aplicacion.dependency_overrides[publico.obtener_repositorio] = lambda: repo
    aplicacion.dependency_overrides[publico.obtener_limitador_eventos] = lambda: limitador
    return TestClient(aplicacion)


def _evento(**campos) -> dict:
    return {"tipo": "visita", "sesion": SESION, **campos}


@pytest.mark.parametrize("tipo", ["visita", "inicio", "clic_agendar"])
def test_un_evento_valido_responde_204_sin_cuerpo(cliente, repo, tipo):
    respuesta = cliente.post("/publico/eventos", json=_evento(tipo=tipo))
    assert respuesta.status_code == 204 and respuesta.content == b""
    assert repo.eventos == [(tipo, SESION, None)]


@pytest.mark.parametrize("seccion", [TITULO, "registro"])
def test_el_abandono_guarda_la_seccion(cliente, repo, seccion):
    assert cliente.post("/publico/eventos", json=_evento(tipo="abandono_seccion", seccion=seccion)).status_code == 204
    assert repo.eventos == [("abandono_seccion", SESION, seccion)]


@pytest.mark.parametrize("tipo", ["otro", "", None, 1, "VISITA", "registro_completado", "informe_entregado", "sesion_agendada"])
def test_tipos_fuera_de_la_lista_dan_422(cliente, repo, tipo):
    """Los tres últimos son del embudo, pero los escribe el servidor: desde el navegador se podrían falsear."""
    assert cliente.post("/publico/eventos", json=_evento(tipo=tipo)).status_code == 422
    assert repo.eventos == []


@pytest.mark.parametrize("cuerpo", [
    {"tipo": "visita"},
    _evento(sesion="no-es-uuid"),
    _evento(correo="ana@empresa.co"),
    _evento(nombre="Ana Ruiz"),
    _evento(ip="203.0.113.7"),
    _evento(tipo="abandono_seccion"),                                   # sin sección no dice dónde abandonó
    _evento(tipo="abandono_seccion", seccion="ana@empresa.co"),         # texto libre: aquí podría colarse un dato personal
    _evento(tipo="visita", seccion=TITULO),                             # la sección solo tiene sentido en el abandono
    [],
])
def test_cuerpos_invalidos_dan_422_y_no_guardan_nada(cliente, repo, cuerpo):
    assert cliente.post("/publico/eventos", json=cuerpo).status_code == 422
    assert repo.eventos == []


def test_un_cuerpo_que_no_es_json_da_422(cliente, repo):
    assert cliente.post("/publico/eventos", content=b"{no").status_code == 422
    assert repo.eventos == []


def test_un_cuerpo_gigante_da_413(cliente, repo):
    assert cliente.post("/publico/eventos", content=b"x" * 70_000).status_code == 413
    assert repo.eventos == []


def test_sendbeacon_como_texto_plano_funciona(cliente, repo):
    """Con JSON, sendBeacon entre orígenes pide un preflight con credenciales que la API no permite (plan §9)."""
    respuesta = cliente.post("/publico/eventos", content=json.dumps(_evento()), headers={"Content-Type": "text/plain;charset=UTF-8"})
    assert respuesta.status_code == 204 and len(repo.eventos) == 1


def test_el_origen_autorizado_recibe_cors_y_no_se_pide_cookie(cliente):
    respuesta = cliente.post("/publico/eventos", json=_evento(), headers={"Origin": "https://jherz.tech"})
    assert respuesta.headers["access-control-allow-origin"] == "https://jherz.tech"
    assert "set-cookie" not in respuesta.headers and "access-control-allow-credentials" not in respuesta.headers


def test_tiene_limite_por_ip_que_no_se_evade_con_una_cabecera_falsa(cliente, repo, limitador):
    limitador.maximo = 2
    for falsa in ("10.0.0.1", "10.0.0.2"):
        assert cliente.post("/publico/eventos", json=_evento(), headers={"X-Forwarded-For": f"{falsa}, 203.0.113.7"}).status_code == 204
    respuesta = cliente.post("/publico/eventos", json=_evento(), headers={"X-Forwarded-For": "10.0.0.3, 203.0.113.7"})
    assert respuesta.status_code == 429 and "retry-after" in respuesta.headers and len(repo.eventos) == 2


def test_los_eventos_no_agotan_el_limite_del_registro():
    assert publico.obtener_limitador_eventos() is not publico.obtener_limitador()


def test_los_eventos_no_se_pueden_leer_por_get(cliente):
    assert cliente.get("/publico/eventos").status_code == 405
