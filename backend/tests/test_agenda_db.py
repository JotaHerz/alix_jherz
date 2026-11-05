"""T11: citas, verificación y recordatorio contra Postgres real (`pytest -m db`), con reloj inyectado (REQ-6.1-6.4, 7.1)."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.notificaciones import outbox
from test_db_publico import _ejecutar, _filas, _registro, base_migrada, repo, url  # noqa: F401  (fixtures)

pytestmark = pytest.mark.db

INICIO = datetime(2026, 11, 10, 15, 0, tzinfo=timezone.utc)


def _diagnostico(repo, url, correo: str = "ana@empresa.co", dias: int = 4, enviado: bool = True) -> str:
    diagnostico = repo.registrar(_registro(correo=correo)).diagnostico_id
    _ejecutar(url, "UPDATE diagnosticos SET creado = now() - make_interval(days => %s), estado_informe = %s WHERE id = %s",
              dias, "enviado" if enviado else "pendiente", diagnostico)
    return diagnostico


def _recordatorios(url) -> list[str]:
    return [f["payload"]["diagnostico_id"] for f in _filas(url, "SELECT payload FROM trabajos WHERE tipo = 'recordatorio' ORDER BY id")]


def _estado(url, diagnostico: str) -> str:
    return _filas(url, "SELECT estado_agenda FROM diagnosticos WHERE id = %s", diagnostico)[0]["estado_agenda"]


def _eventos(url, tipo: str) -> int:
    return len(_filas(url, "SELECT id FROM eventos_embudo WHERE tipo = %s", tipo))


AHORA = datetime.now(timezone.utc)


# --- Confirmar y agendar -----------------------------------------------------------------------------
def test_confirmar_verifica_y_suma_el_peso_sin_cambiar_el_inicial(repo, url):
    diagnostico = _diagnostico(repo, url)
    _ejecutar(url, "UPDATE diagnosticos SET lead_score_inicial = 50, lead_score = 50, peso_correo_verificado = 7 WHERE id = %s", diagnostico)
    titular = repo.confirmar_agenda(diagnostico)
    assert titular == {"nombre": "Ana Ruiz", "correo": "ana@empresa.co"}
    assert _filas(url, "SELECT correo_verificado FROM prospectos")[0]["correo_verificado"] is not None
    fila = _filas(url, "SELECT lead_score, lead_score_inicial FROM diagnosticos WHERE id = %s", diagnostico)[0]
    assert fila == {"lead_score": 57, "lead_score_inicial": 50}


def test_repetir_no_suma_de_nuevo_ni_cambia_la_fecha(repo, url):
    diagnostico = _diagnostico(repo, url)
    _ejecutar(url, "UPDATE diagnosticos SET lead_score_inicial = 50, lead_score = 50, peso_correo_verificado = 7 WHERE id = %s", diagnostico)
    repo.confirmar_agenda(diagnostico)
    fecha = _filas(url, "SELECT correo_verificado FROM prospectos")
    repo.confirmar_agenda(diagnostico)
    assert _filas(url, "SELECT correo_verificado FROM prospectos") == fecha
    assert _filas(url, "SELECT lead_score FROM diagnosticos")[0]["lead_score"] == 57


def test_confirmar_no_marca_la_sesion_como_agendada(repo, url):
    diagnostico = _diagnostico(repo, url)
    repo.confirmar_agenda(diagnostico)
    assert _estado(url, diagnostico) == "sin_agendar" and _filas(url, "SELECT id FROM citas") == []


def test_sin_titular_devuelve_none(repo, url):
    diagnostico = _diagnostico(repo, url)
    _ejecutar(url, "DELETE FROM prospectos")
    assert repo.confirmar_agenda(diagnostico) is None
    assert repo.confirmar_agenda(str(uuid.uuid4())) is None


# --- Citas ---------------------------------------------------------------------------------------------
def test_la_cita_se_asocia_y_no_verifica_el_correo(repo, url):
    diagnostico = _diagnostico(repo, url)
    antes = _filas(url, "SELECT lead_score FROM diagnosticos")
    repo.registrar_cita(diagnostico, "cal-1", INICIO)
    cita = _filas(url, "SELECT diagnostico_id, proveedor_ref, inicio, estado FROM citas")[0]
    assert str(cita["diagnostico_id"]) == diagnostico and cita["proveedor_ref"] == "cal-1"
    assert cita["inicio"] == INICIO and cita["estado"] == "confirmada"
    assert _estado(url, diagnostico) == "agendada" and _eventos(url, "sesion_agendada") == 1
    assert _filas(url, "SELECT correo_verificado FROM prospectos")[0]["correo_verificado"] is None     # REQ-6.1
    assert _filas(url, "SELECT lead_score FROM diagnosticos") == antes


def test_un_webhook_repetido_no_duplica_nada(repo, url):
    diagnostico = _diagnostico(repo, url)
    repo.registrar_cita(diagnostico, "cal-1", INICIO)
    repo.registrar_cita(diagnostico, "cal-1", INICIO)
    assert len(_filas(url, "SELECT id FROM citas")) == 1 and _eventos(url, "sesion_agendada") == 1


def test_una_cita_de_un_diagnostico_inexistente_o_suprimido_se_ignora(repo, url):
    diagnostico = _diagnostico(repo, url)
    _ejecutar(url, "DELETE FROM prospectos")
    repo.registrar_cita(diagnostico, "cal-1", INICIO)
    repo.registrar_cita(str(uuid.uuid4()), "cal-2", INICIO)
    assert _filas(url, "SELECT id FROM citas") == [] and _estado(url, diagnostico) == "sin_agendar"


def test_reprogramar_deja_la_nueva_vigente_y_no_cuenta_otra_sesion(repo, url):
    diagnostico = _diagnostico(repo, url)
    repo.registrar_cita(diagnostico, "cal-1", INICIO)
    nuevo = INICIO + timedelta(days=2)
    repo.reprogramar_cita(None, "cal-2", "cal-1", nuevo)        # sin metadatos: se ubica por la anterior
    citas = {f["proveedor_ref"]: f for f in _filas(url, "SELECT proveedor_ref, inicio, estado FROM citas")}
    assert citas["cal-1"]["estado"] == "reprogramada"
    assert citas["cal-2"]["estado"] == "confirmada" and citas["cal-2"]["inicio"] == nuevo
    assert _estado(url, diagnostico) == "agendada" and _eventos(url, "sesion_agendada") == 1


def test_reprogramar_sin_ninguna_referencia_se_ignora(repo, url):
    repo.reprogramar_cita(None, "cal-2", "no-existe", INICIO)
    assert _filas(url, "SELECT id FROM citas") == []


def test_cancelar_la_unica_cita_vuelve_a_sin_agendar(repo, url):
    diagnostico = _diagnostico(repo, url)
    repo.registrar_cita(diagnostico, "cal-1", INICIO)
    repo.cancelar_cita("cal-1")
    assert _filas(url, "SELECT estado FROM citas")[0]["estado"] == "cancelada" and _estado(url, diagnostico) == "sin_agendar"


def test_cancelar_una_cita_con_otra_vigente_sigue_agendada(repo, url):
    diagnostico = _diagnostico(repo, url)
    repo.registrar_cita(diagnostico, "cal-1", INICIO)
    repo.registrar_cita(diagnostico, "cal-2", INICIO)
    repo.cancelar_cita("cal-1")
    assert _estado(url, diagnostico) == "agendada"


def test_cancelar_una_cita_desconocida_no_hace_nada(repo, url):
    repo.cancelar_cita("no-existe")
    assert _filas(url, "SELECT id FROM citas") == []


def test_un_webhook_tardio_no_revive_una_cita_cancelada(repo, url):
    diagnostico = _diagnostico(repo, url)
    repo.registrar_cita(diagnostico, "cal-1", INICIO)
    repo.cancelar_cita("cal-1")
    repo.registrar_cita(diagnostico, "cal-1", INICIO)
    assert _filas(url, "SELECT estado FROM citas")[0]["estado"] == "cancelada" and _estado(url, diagnostico) == "sin_agendar"


# --- Recordatorio ---------------------------------------------------------------------------------------
def test_a_los_3_dias_se_encola_con_o_sin_correo_verificado(repo, url):
    sin_verificar = _diagnostico(repo, url, "a@x.co")
    verificado = _diagnostico(repo, url, "b@x.co")
    repo.confirmar_agenda(verificado)
    assert repo.encolar_recordatorios(AHORA) == 2
    assert set(_recordatorios(url)) == {sin_verificar, verificado}


def test_el_limite_de_los_3_dias_lo_decide_el_reloj_inyectado(repo, url):
    diagnostico = _diagnostico(repo, url, dias=0)
    creado = _filas(url, "SELECT creado FROM diagnosticos WHERE id = %s", diagnostico)[0]["creado"]
    assert repo.encolar_recordatorios(creado + timedelta(days=3) - timedelta(seconds=1)) == 0
    assert repo.encolar_recordatorios(creado + timedelta(days=3)) == 1


def test_el_recordatorio_es_unico(repo, url):
    _diagnostico(repo, url)
    assert repo.encolar_recordatorios(AHORA) == 1
    assert repo.encolar_recordatorios(AHORA + timedelta(days=30)) == 0
    assert len(_recordatorios(url)) == 1


def test_el_recordatorio_es_unico_por_titular_aunque_tenga_varios_diagnosticos(repo, url):
    _diagnostico(repo, url, dias=6)
    ultimo = _diagnostico(repo, url, dias=4)
    repo.encolar_recordatorios(AHORA)
    assert _recordatorios(url) == [ultimo]
    otro = _diagnostico(repo, url, dias=3)
    assert repo.encolar_recordatorios(AHORA + timedelta(days=5)) == 0
    assert otro not in _recordatorios(url)


def test_un_diagnostico_nuevo_aplaza_el_recordatorio(repo, url):
    _diagnostico(repo, url, dias=6)
    _diagnostico(repo, url, dias=1)
    assert repo.encolar_recordatorios(AHORA) == 0


def test_con_los_envios_detenidos_no_hay_recordatorio(repo, url):
    repo.detener_envios(_diagnostico(repo, url))
    assert repo.encolar_recordatorios(AHORA) == 0


def test_con_la_sesion_agendada_no_hay_recordatorio(repo, url):
    repo.registrar_cita(_diagnostico(repo, url), "cal-1", INICIO)
    assert repo.encolar_recordatorios(AHORA) == 0


def test_si_agendo_con_otro_diagnostico_no_hay_recordatorio(repo, url):
    repo.registrar_cita(_diagnostico(repo, url, dias=6), "cal-1", INICIO)
    _diagnostico(repo, url, dias=4)
    assert repo.encolar_recordatorios(AHORA) == 0


def test_sin_informe_enviado_no_hay_recordatorio(repo, url):
    """El texto dice "le enviamos el informe": no puede salir si está pendiente o rebotó."""
    _diagnostico(repo, url, enviado=False)
    assert repo.encolar_recordatorios(AHORA) == 0


def test_sin_titular_no_hay_recordatorio(repo, url):
    _diagnostico(repo, url)
    _ejecutar(url, "DELETE FROM prospectos")
    assert repo.encolar_recordatorios(AHORA) == 0


def test_el_recordatorio_guarda_solo_el_id(repo, url):
    diagnostico = _diagnostico(repo, url)
    repo.encolar_recordatorios(AHORA)
    assert _filas(url, "SELECT payload FROM trabajos WHERE tipo = 'recordatorio'")[0]["payload"] == {"diagnostico_id": diagnostico}


# --- Al enviar: lo que cambió mientras esperaba en la cola ---------------------------------------------------
class Proveedor:
    def __init__(self):
        self.mensajes = []

    def enviar(self, mensaje, clave):
        self.mensajes.append(mensaje)
        return "ref"


def _procesar_solo_recordatorios(repo, url, proveedor) -> None:
    _ejecutar(url, "UPDATE trabajos SET estado = 'enviado' WHERE tipo <> 'recordatorio'")
    while outbox.procesar_siguiente(repo, proveedor):
        pass


@pytest.fixture
def _secreto(monkeypatch):
    from app.config import config
    monkeypatch.setattr(config, "enlaces_secreto", "secreto")


@pytest.mark.usefixtures("_secreto")
def test_el_recordatorio_sale_con_el_enlace_para_agendar_y_detener(repo, url):
    _diagnostico(repo, url)
    repo.encolar_recordatorios(AHORA)
    proveedor = Proveedor()
    _procesar_solo_recordatorios(repo, url, proveedor)
    assert len(proveedor.mensajes) == 1
    html = proveedor.mensajes[0].html
    assert "/publico/agendar/" in html and "/publico/envios/detener/" in html


@pytest.mark.usefixtures("_secreto")
@pytest.mark.parametrize("accion", ["detener", "agendar"])
def test_si_algo_cambio_antes_de_enviar_no_sale(repo, url, accion):
    diagnostico = _diagnostico(repo, url)
    repo.encolar_recordatorios(AHORA)
    if accion == "detener":
        repo.detener_envios(diagnostico)
    else:
        repo.registrar_cita(diagnostico, "cal-1", INICIO)
    proveedor = Proveedor()
    _procesar_solo_recordatorios(repo, url, proveedor)
    assert proveedor.mensajes == []
    assert _filas(url, "SELECT estado FROM trabajos WHERE tipo = 'recordatorio'")[0]["estado"] == "omitido"
