"""T12: los eventos contra Postgres real (`pytest -m db`): no guardan IP, correo ni nombre (REQ-9.1, 9.2)."""
import logging
import uuid

import pytest
from fastapi.testclient import TestClient

from app.api import publico
from app.main import crear_app
from app.seguridad.limite import LimitadorPorIP
from test_db_publico import _filas, _registro, base_migrada, repo, url  # noqa: F401  (fixtures)

pytestmark = pytest.mark.db

IP = "203.0.113.77"
PROHIBIDOS = (IP, "ana@empresa.co", "Ana Ruiz", "Empresa SAS")


@pytest.fixture
def cliente(repo):
    aplicacion = crear_app(habilitar_consola=False)
    aplicacion.dependency_overrides[publico.obtener_repositorio] = lambda: repo
    aplicacion.dependency_overrides[publico.obtener_limitador_eventos] = lambda: LimitadorPorIP(100, 3600)
    return TestClient(aplicacion)


def _eventos(url) -> list[dict]:
    return _filas(url, "SELECT * FROM eventos_embudo ORDER BY id")


def test_la_tabla_no_tiene_columnas_para_datos_personales(url):
    columnas = {f["column_name"] for f in _filas(
        url, "SELECT column_name FROM information_schema.columns WHERE table_name = 'eventos_embudo'")}
    assert columnas == {"id", "tipo", "sesion", "seccion", "creado"}


def test_el_evento_guarda_solo_lo_declarado(cliente, url):
    sesion = str(uuid.uuid4())
    cabeceras = {"X-Forwarded-For": IP, "User-Agent": "Ana Ruiz ana@empresa.co", "Referer": "https://jherz.tech/?correo=ana@empresa.co"}
    assert cliente.post("/publico/eventos", json={"tipo": "inicio", "sesion": sesion}, headers=cabeceras).status_code == 204
    fila = _eventos(url)[0]
    assert fila["tipo"] == "inicio" and str(fila["sesion"]) == sesion and fila["seccion"] is None
    assert not [p for p in PROHIBIDOS if p in str(_eventos(url))]


def test_un_evento_no_deja_la_ip_en_los_logs(cliente, caplog):
    with caplog.at_level(logging.DEBUG):
        cliente.post("/publico/eventos", json={"tipo": "visita", "sesion": str(uuid.uuid4())}, headers={"X-Forwarded-For": IP})
    assert IP not in caplog.text


def test_el_registro_deja_un_evento_sin_datos_ni_vinculo_con_el_diagnostico(repo, url):
    diagnostico = repo.registrar(_registro()).diagnostico_id
    eventos = _eventos(url)
    assert [e["tipo"] for e in eventos] == ["registro_completado"] and eventos[0]["sesion"] is None
    assert diagnostico not in str(eventos) and not [p for p in PROHIBIDOS if p in str(eventos)]


def test_un_registro_repetido_no_cuenta_dos_veces(repo, url):
    registro = _registro()
    repo.registrar(registro)
    assert repo.registrar(registro).creado is False
    assert len(_eventos(url)) == 1


def _trabajo_informe(url) -> dict:
    return _filas(url, "SELECT id, tipo, payload FROM trabajos WHERE tipo = 'enviar_informe'")[0]


def test_enviar_el_informe_deja_un_evento_una_sola_vez(repo, url):
    repo.registrar(_registro())
    trabajo = _trabajo_informe(url)
    repo.marcar_enviado(trabajo, "ref-1")
    repo.marcar_enviado(trabajo, "ref-1")
    assert [e["tipo"] for e in _eventos(url)] == ["registro_completado", "informe_entregado"]


def test_si_el_rebote_llego_primero_no_cuenta_como_entregado(repo, url):
    repo.registrar(_registro())
    trabajo = _trabajo_informe(url)
    repo.marcar_rebote(trabajo["payload"]["diagnostico_id"])
    repo.marcar_enviado(trabajo, "ref-1")
    assert "informe_entregado" not in [e["tipo"] for e in _eventos(url)]


def test_otros_correos_no_cuentan_como_informe_entregado(repo, url):
    repo.registrar(_registro())
    aviso = _filas(url, "SELECT id, tipo, payload FROM trabajos WHERE tipo = 'notificar_admin'")[0]
    repo.marcar_enviado(aviso, "ref-2")
    assert [e["tipo"] for e in _eventos(url)] == ["registro_completado"]
