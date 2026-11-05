"""T10: la cola de envíos contra Postgres real (`pytest -m db`), con proveedor y PDF falsos (plan §8)."""
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import metodologia
from app.api import publico
from app.config import config
from app.main import crear_app
from app.notificaciones import outbox, worker
from app.notificaciones.correo import ErrorEnvio
from app.seguridad.limite import LimitadorPorIP
from test_db_publico import RESPUESTAS, _ejecutar, _filas, _registro, base_migrada, repo, url  # noqa: F401  (fixtures)

pytestmark = pytest.mark.db

ID_TRABAJO_INFORME = "SELECT * FROM trabajos WHERE tipo = 'enviar_informe' ORDER BY id"


class ProveedorFalso:
    def __init__(self):
        self.enviados: list[tuple] = []       # (mensaje, clave)
        self.fallar_veces = 0
        self.antes_de_enviar = None

    def enviar(self, mensaje, clave: str) -> str:
        if self.antes_de_enviar:
            self.antes_de_enviar()
        if self.fallar_veces > 0:
            self.fallar_veces -= 1
            raise ErrorEnvio("resend_500")
        self.enviados.append((mensaje, clave))
        return f"email-{len(self.enviados)}"

    def para(self, tipo: str) -> list:
        return [m for m, _ in self.enviados if m.etiquetas.get("tipo") == tipo]


@pytest.fixture(autouse=True)
def _configuracion(monkeypatch):
    monkeypatch.setattr(config, "enlaces_secreto", "secreto")
    monkeypatch.setattr(config, "admin_correo", "admin@ejemplo.co")
    monkeypatch.setattr(config, "alix_url_publica", "https://api.ejemplo.co")


@pytest.fixture
def proveedor() -> ProveedorFalso:
    return ProveedorFalso()


def _pdf(*_args, **_kwargs) -> bytes:
    return b"%PDF-falso"


def _procesar_todo(repo, proveedor) -> None:
    while outbox.procesar_siguiente(repo, proveedor, generar_pdf=_pdf):
        pass


def _vencer_espera(url: str) -> None:
    _ejecutar(url, "UPDATE trabajos SET proximo_intento = now() WHERE estado = 'pendiente'")


# --- Flujo normal -----------------------------------------------------------------------------
def test_envia_informe_y_notificacion_y_guarda_enviado(repo, url, proveedor):
    registro = repo.registrar(_registro())
    _procesar_todo(repo, proveedor)
    assert len(proveedor.para("enviar_informe")) == 1 and len(proveedor.para("notificar_admin")) == 1
    trabajos = _filas(url, "SELECT * FROM trabajos ORDER BY id")
    assert [t["estado"] for t in trabajos] == ["enviado", "enviado"]
    assert all(t["enviado"] and t["proveedor_ref"] and t["reservado_hasta"] is None for t in trabajos)
    assert _filas(url, "SELECT estado_informe FROM diagnosticos WHERE id = %s", registro.diagnostico_id)[0]["estado_informe"] == "enviado"


def test_cola_vacia_no_hace_nada(repo, proveedor):
    assert outbox.procesar_siguiente(repo, proveedor, generar_pdf=_pdf) is False


def test_el_pdf_sale_del_diagnostico_guardado_y_se_adjunta(repo, proveedor):
    repo.registrar(_registro())
    recibido = {}

    def generar(resultado, organizacion=None, fecha=None):
        recibido.update(resultado=resultado, organizacion=organizacion, fecha=fecha)
        return b"%PDF-real"
    while outbox.procesar_siguiente(repo, proveedor, generar_pdf=generar):
        pass
    assert recibido["organizacion"] == "Empresa SAS" and recibido["fecha"] is not None
    assert "lead_score_inicial" not in recibido["resultado"]
    assert proveedor.para("enviar_informe")[0].adjuntos[0].contenido == b"%PDF-real"


def test_la_clave_de_idempotencia_es_el_id_del_trabajo(repo, url, proveedor):
    repo.registrar(_registro())
    _procesar_todo(repo, proveedor)
    ids = {f'trabajo-{t["id"]}' for t in _filas(url, "SELECT id FROM trabajos")}
    assert {clave for _, clave in proveedor.enviados} == ids


def test_el_payload_sigue_sin_datos_personales_tras_procesar(repo, url, proveedor):
    repo.registrar(_registro())
    proveedor.fallar_veces = 1
    _procesar_todo(repo, proveedor)
    for trabajo in _filas(url, "SELECT payload::text AS p, ultimo_error FROM trabajos"):
        for dato in ("ana@empresa.co", "Ana Ruiz", "Empresa SAS"):
            assert dato not in trabajo["p"] and dato not in (trabajo["ultimo_error"] or "")


# --- Reintentos -------------------------------------------------------------------------------
def test_un_fallo_reprograma_con_espera_creciente(repo, url, proveedor):
    repo.registrar(_registro())
    _ejecutar(url, "UPDATE trabajos SET estado = 'enviado' WHERE tipo = 'notificar_admin'")
    proveedor.fallar_veces = 3
    esperas = []
    for _ in range(3):
        assert outbox.procesar_siguiente(repo, proveedor, generar_pdf=_pdf) is True
        t = _filas(url, ID_TRABAJO_INFORME)[0]
        assert t["estado"] == "pendiente" and t["reservado_hasta"] is None and t["ultimo_error"] == "resend_500"
        esperas.append(_filas(url, "SELECT proximo_intento - now() AS d FROM trabajos WHERE id = %s", t["id"])[0]["d"])
        _vencer_espera_de(url, t["id"])
    assert [t["intentos"] for t in _filas(url, ID_TRABAJO_INFORME)] == [3]
    assert timedelta(seconds=50) < esperas[0] <= timedelta(minutes=1)
    assert timedelta(minutes=4) < esperas[1] <= timedelta(minutes=5)
    assert timedelta(minutes=14) < esperas[2] <= timedelta(minutes=15)


def _vencer_espera_de(url: str, trabajo_id: int) -> None:
    _ejecutar(url, "UPDATE trabajos SET proximo_intento = now() WHERE id = %s", trabajo_id)


def test_tras_3_reintentos_queda_no_entregado_y_avisa_una_vez(repo, url, proveedor):
    registro = repo.registrar(_registro())
    _ejecutar(url, "UPDATE trabajos SET proximo_intento = now() + interval '1 hour' WHERE tipo = 'notificar_admin'")
    proveedor.fallar_veces = 4
    for _ in range(4):
        assert outbox.procesar_siguiente(repo, proveedor, generar_pdf=_pdf) is True
        _ejecutar(url, "UPDATE trabajos SET proximo_intento = now() WHERE tipo = 'enviar_informe' AND estado = 'pendiente'")
    informe = _filas(url, ID_TRABAJO_INFORME)[0]
    assert (informe["estado"], informe["intentos"]) == ("fallido", 4)
    assert _filas(url, "SELECT estado_informe FROM diagnosticos")[0]["estado_informe"] == "no_entregado"
    avisos = _filas(url, "SELECT payload FROM trabajos WHERE payload ? 'motivo'")
    assert [a["payload"] for a in avisos] == [{"diagnostico_id": registro.diagnostico_id, "motivo": "informe_no_entregado"}]
    _procesar_todo(repo, proveedor)
    asuntos = [m.asunto.lower() for m in proveedor.para("notificar_admin")]
    assert any("no se entregó" in a for a in asuntos)
    assert proveedor.para("enviar_informe") == []


def test_un_trabajo_fallido_no_se_vuelve_a_tomar(repo, url, proveedor):
    repo.registrar(_registro())
    _ejecutar(url, "UPDATE trabajos SET estado = 'fallido'")
    assert outbox.procesar_siguiente(repo, proveedor, generar_pdf=_pdf) is False


def test_si_falla_la_notificacion_al_admin_no_toca_el_informe(repo, url, proveedor):
    repo.registrar(_registro())
    _ejecutar(url, "UPDATE trabajos SET estado = 'enviado' WHERE tipo = 'enviar_informe'")
    _ejecutar(url, "UPDATE diagnosticos SET estado_informe = 'enviado'")
    proveedor.fallar_veces = 4
    for _ in range(4):
        outbox.procesar_siguiente(repo, proveedor, generar_pdf=_pdf)
        _vencer_espera(url)
    assert _filas(url, "SELECT estado_informe FROM diagnosticos")[0]["estado_informe"] == "enviado"
    assert _filas(url, "SELECT count(*) AS n FROM trabajos WHERE payload ? 'motivo'")[0]["n"] == 0


def test_un_error_con_datos_personales_no_llega_a_la_base_ni_a_los_logs(repo, url, proveedor, caplog):
    repo.registrar(_registro())

    def explota(*_args, **_kwargs):
        raise RuntimeError("fallo con ana@empresa.co")
    outbox.procesar_siguiente(repo, proveedor, generar_pdf=explota)
    assert _filas(url, ID_TRABAJO_INFORME)[0]["ultimo_error"] == "RuntimeError"
    assert "ana@empresa.co" not in caplog.text


# --- Reserva ----------------------------------------------------------------------------------
def test_durante_el_envio_la_fila_no_queda_bloqueada(repo, url, proveedor):
    """La reserva es una transacción corta: el PDF y el envío van fuera."""
    repo.registrar(_registro())
    comprobado = []

    def comprobar():
        with psycopg.connect(url) as con:
            con.execute("SELECT id FROM trabajos FOR UPDATE NOWAIT")     # falla si alguien tiene el bloqueo
            comprobado.append(con.execute("SELECT count(*) FROM trabajos WHERE reservado_hasta > now()").fetchone()[0])
    proveedor.antes_de_enviar = comprobar
    outbox.procesar_siguiente(repo, proveedor, generar_pdf=_pdf)
    assert comprobado == [1]


def test_la_reserva_dura_10_minutos(repo, url):
    repo.registrar(_registro())
    trabajo = repo.reservar_trabajo()
    resto = _filas(url, "SELECT reservado_hasta - now() AS d FROM trabajos WHERE id = %s", trabajo["id"])[0]["d"]
    assert timedelta(minutes=9) < resto <= timedelta(minutes=10)


def test_un_trabajo_reservado_no_se_toma_dos_veces(repo):
    repo.registrar(_registro())       # 2 trabajos
    assert repo.reservar_trabajo() is not None and repo.reservar_trabajo() is not None
    assert repo.reservar_trabajo() is None


def test_una_reserva_vencida_se_retoma_con_la_misma_clave(repo, url, proveedor):
    repo.registrar(_registro())
    trabajo = repo.reservar_trabajo()      # el proceso muere aquí, sin marcar nada
    _ejecutar(url, "UPDATE trabajos SET reservado_hasta = now() - interval '1 second' WHERE id = %s", trabajo["id"])
    _procesar_todo(repo, proveedor)
    claves = [clave for _, clave in proveedor.enviados]
    assert f'trabajo-{trabajo["id"]}' in claves and len(set(claves)) == 2


def test_un_reintento_envia_exactamente_el_mismo_contenido(repo, url):
    """Con otro contenido bajo la misma clave, Resend responde 409 invalid_idempotent_request."""
    repo.registrar(_registro())
    _ejecutar(url, "UPDATE trabajos SET estado = 'enviado' WHERE tipo = 'notificar_admin'")
    capturados = []

    class Falla(ProveedorFalso):
        def enviar(self, mensaje, clave):
            capturados.append((mensaje, clave))
            raise ErrorEnvio("resend_500")
    outbox.procesar_siguiente(repo, Falla(), generar_pdf=_pdf)
    _vencer_espera(url)
    outbox.procesar_siguiente(repo, Falla(), generar_pdf=_pdf)
    assert capturados[0] == capturados[1]


def test_dos_procesos_no_reservan_el_mismo_trabajo(repo, url):
    for i in range(10):
        repo.registrar(_registro(correo=f"p{i}@empresa.co"))
    with ThreadPoolExecutor(8) as hilos:
        reservas = list(hilos.map(lambda _: repo.reservar_trabajo(), range(20)))
    ids = [r["id"] for r in reservas if r]
    assert len(ids) == 20 and len(set(ids)) == 20


# --- p95 ----------------------------------------------------------------------------------------
def test_p95_del_informe_es_enviado_menos_creado(repo, url):
    assert repo.p95_informe_segundos() is None
    for i in range(1, 21):
        repo.registrar(_registro(correo=f"p{i}@empresa.co"))
    _ejecutar(url, "UPDATE trabajos SET enviado = creado + make_interval(secs => id) WHERE tipo = 'enviar_informe'")
    _ejecutar(url, "UPDATE trabajos SET enviado = creado + interval '9 hours' WHERE tipo = 'notificar_admin'")
    segundos = sorted(float(t["id"]) for t in _filas(url, ID_TRABAJO_INFORME))
    posicion = 0.95 * (len(segundos) - 1)
    bajo = int(posicion)
    esperado = segundos[bajo] + (segundos[bajo + 1] - segundos[bajo]) * (posicion - bajo)
    assert repo.p95_informe_segundos() == pytest.approx(esperado, abs=0.01)


# --- Casos límite -------------------------------------------------------------------------------
def test_con_dos_diagnosticos_del_mismo_correo_se_envia_el_mas_reciente(repo, url, proveedor):
    primero = repo.registrar(_registro())
    _ejecutar(url, "UPDATE diagnosticos SET creado = creado - interval '1 minute'")
    segundo = repo.registrar(_registro())
    _procesar_todo(repo, proveedor)
    informes = proveedor.para("enviar_informe")
    assert [m.etiquetas["diagnostico_id"] for m in informes] == [segundo.diagnostico_id]
    estados = {str(f["id"]): f["estado_informe"] for f in _filas(url, "SELECT id, estado_informe FROM diagnosticos")}
    assert estados == {primero.diagnostico_id: "reemplazado", segundo.diagnostico_id: "enviado"}
    assert len(proveedor.para("notificar_admin")) == 2


def test_tras_una_supresion_no_se_envia_nada(repo, url, proveedor):
    repo.registrar(_registro())
    _ejecutar(url, "DELETE FROM registros_diagnostico")
    _ejecutar(url, "DELETE FROM prospectos")
    _procesar_todo(repo, proveedor)
    assert proveedor.enviados == []
    assert {t["estado"] for t in _filas(url, "SELECT estado FROM trabajos")} == {"omitido"}


def _encolar_recordatorio(url: str, diagnostico_id: str) -> None:
    _ejecutar(url, "UPDATE trabajos SET estado = 'enviado'")
    with psycopg.connect(url) as con:
        con.execute("INSERT INTO trabajos (tipo, payload) VALUES ('recordatorio', %s)",
                    (psycopg.types.json.Jsonb({"diagnostico_id": diagnostico_id}),))


def test_recordatorio_se_envia_sin_correo_verificado(repo, url, proveedor):
    registro = repo.registrar(_registro())
    _encolar_recordatorio(url, registro.diagnostico_id)
    _procesar_todo(repo, proveedor)
    assert len(proveedor.para("recordatorio")) == 1


def test_con_los_envios_detenidos_no_hay_recordatorio(repo, url, proveedor):
    registro = repo.registrar(_registro())
    repo.detener_envios(registro.diagnostico_id)
    _encolar_recordatorio(url, registro.diagnostico_id)
    _procesar_todo(repo, proveedor)
    assert proveedor.enviados == []
    assert _filas(url, "SELECT estado FROM trabajos WHERE tipo = 'recordatorio'")[0]["estado"] == "omitido"


# --- Detener envíos -----------------------------------------------------------------------------
def test_detener_no_verifica_el_correo_ni_cambia_el_lead_score(repo, url):
    registro = repo.registrar(_registro())
    antes = _filas(url, "SELECT lead_score FROM diagnosticos")[0]["lead_score"]
    repo.detener_envios(registro.diagnostico_id)
    fila = _filas(url, "SELECT * FROM prospectos")[0]
    assert fila["envios_detenidos"] is not None and fila["correo_verificado"] is None
    assert _filas(url, "SELECT lead_score FROM diagnosticos")[0]["lead_score"] == antes


def test_repetir_detener_conserva_la_fecha_original(repo, url):
    registro = repo.registrar(_registro())
    repo.detener_envios(registro.diagnostico_id)
    primera = _filas(url, "SELECT envios_detenidos AS f FROM prospectos")[0]["f"]
    repo.detener_envios(registro.diagnostico_id)
    assert _filas(url, "SELECT envios_detenidos AS f FROM prospectos")[0]["f"] == primera


def test_detener_tras_una_supresion_no_falla(repo, url):
    registro = repo.registrar(_registro())
    _ejecutar(url, "DELETE FROM prospectos")
    repo.detener_envios(registro.diagnostico_id)


# --- Rebote -------------------------------------------------------------------------------------
def test_rebote_marca_no_entregado_y_avisa(repo, url):
    registro = repo.registrar(_registro())
    _ejecutar(url, "UPDATE trabajos SET estado = 'enviado'")
    repo.marcar_rebote(registro.diagnostico_id)
    assert _filas(url, "SELECT estado_informe FROM diagnosticos")[0]["estado_informe"] == "no_entregado"
    assert [t["payload"]["motivo"] for t in _filas(url, "SELECT payload FROM trabajos WHERE payload ? 'motivo'")] == ["informe_no_entregado"]


def test_un_webhook_repetido_no_duplica_el_aviso(repo, url):
    registro = repo.registrar(_registro())
    repo.marcar_rebote(registro.diagnostico_id)
    repo.marcar_rebote(registro.diagnostico_id)
    assert _filas(url, "SELECT count(*) AS n FROM trabajos WHERE payload ? 'motivo'")[0]["n"] == 1


def test_rebote_antes_de_guardar_el_envio_no_se_pierde(repo, url, proveedor):
    """El rebote puede llegar mientras el worker todavía no guarda el resultado."""
    registro = repo.registrar(_registro())
    proveedor.antes_de_enviar = lambda: repo.marcar_rebote(registro.diagnostico_id)
    _procesar_todo(repo, proveedor)
    assert _filas(url, "SELECT estado_informe FROM diagnosticos")[0]["estado_informe"] == "no_entregado"


def test_rebote_de_un_diagnostico_desconocido_no_falla(repo, url):
    repo.marcar_rebote("6b1f0c58-3a55-4d0e-9d7e-0f6f6f0a1b2c")
    assert _filas(url, "SELECT count(*) AS n FROM trabajos")[0]["n"] == 0


# --- De punta a punta ---------------------------------------------------------------------------
def test_del_registro_al_correo_y_al_enlace_de_detener(url, repo, proveedor):
    aplicacion = crear_app(habilitar_consola=False)
    aplicacion.dependency_overrides[publico.obtener_repositorio] = lambda: repo
    aplicacion.dependency_overrides[publico.obtener_verificador] = lambda: lambda token: True
    aplicacion.dependency_overrides[publico.obtener_limitador] = lambda: LimitadorPorIP(1000, 3600)
    cliente = TestClient(aplicacion)
    cuerpo = {
        "respuestas": RESPUESTAS,
        "registro": {"correo": "ana@empresa.co", "nombre": "Ana Ruiz", "organizacion": "Empresa SAS", "cargo": "G", "ciudad": "B"},
        "consentimiento": {"acepta_informe_contacto": True, "acepta_contenido": True,
                           "version_autorizacion": metodologia.politica_autorizacion()["vigente"]},
        "turnstile_token": "t",
    }
    respuesta = cliente.post("/publico/diagnosticos", json=cuerpo, headers={"Idempotency-Key": str(uuid.uuid4())})
    assert respuesta.status_code == 201
    diagnostico_id = respuesta.json()["diagnostico_id"]

    _procesar_todo(repo, proveedor)
    informe = proveedor.para("enviar_informe")[0]
    assert informe.para == "ana@empresa.co" and informe.adjuntos and "Confirmar suscripción" in informe.html
    assert ">90<" in proveedor.para("notificar_admin")[0].html      # lead score inicial, solo al administrador

    _encolar_recordatorio(url, diagnostico_id)
    assert outbox.procesar_siguiente(repo, proveedor, generar_pdf=_pdf) is True
    recordatorio = proveedor.para("recordatorio")[0]
    enlace = re.search(r'href="https://api\.ejemplo\.co(/publico/envios/detener/[^"]+)"', recordatorio.html).group(1)

    assert cliente.get(enlace).status_code == 200
    assert _filas(url, "SELECT envios_detenidos FROM prospectos")[0]["envios_detenidos"] is None      # abrirlo no cambia nada
    assert cliente.post(enlace).status_code == 200
    fila = _filas(url, "SELECT envios_detenidos, correo_verificado FROM prospectos")[0]
    assert fila["envios_detenidos"] is not None and fila["correo_verificado"] is None

    _encolar_recordatorio(url, diagnostico_id)
    _procesar_todo(repo, proveedor)
    assert len(proveedor.para("recordatorio")) == 1      # el segundo se omite


# --- Worker -------------------------------------------------------------------------------------
def test_el_worker_procesa_la_cola_y_se_detiene(repo, url, proveedor):
    repo.registrar(_registro())
    hecho = threading.Event()
    original = proveedor.enviar

    def enviar(mensaje, clave):
        ref = original(mensaje, clave)
        if len(proveedor.enviados) == 2:
            hecho.set()
        return ref
    proveedor.enviar = enviar
    hilo = worker.Worker(lambda: outbox.procesar_siguiente(repo, proveedor, generar_pdf=_pdf), intervalo=0.01)
    hilo.arrancar()
    assert hecho.wait(10)
    hilo.detener()
    assert not hilo.vivo()


def test_el_worker_sobrevive_a_un_error_de_la_base(caplog):
    llamadas = []
    hecho = threading.Event()

    def procesar():
        llamadas.append(1)
        if len(llamadas) == 1:
            raise psycopg.OperationalError("sin base ana@empresa.co")
        hecho.set()
        return False
    hilo = worker.Worker(procesar, intervalo=0.01)
    hilo.arrancar()
    assert hecho.wait(10)
    hilo.detener()
    assert "ana@empresa.co" not in caplog.text


@pytest.mark.parametrize("campo", ["resend_api_key", "admin_correo", "enlaces_secreto"])
def test_el_worker_activo_exige_su_configuracion(monkeypatch, campo):
    monkeypatch.setattr(config, "alix_worker_activo", True)
    monkeypatch.setattr(config, "resend_api_key", "re_x")
    monkeypatch.setattr(config, campo, "")
    with pytest.raises(RuntimeError, match=campo.upper()):
        with TestClient(crear_app(habilitar_consola=False)):
            pass


def test_sin_activar_no_arranca_ningun_worker(monkeypatch):
    monkeypatch.setattr(config, "alix_worker_activo", False)
    antes = threading.active_count()
    with TestClient(crear_app(habilitar_consola=False)) as cliente:
        assert cliente.get("/publico/salud").status_code == 200
        assert not any(isinstance(h, threading.Thread) and h.name == worker.NOMBRE_HILO for h in threading.enumerate())
    assert threading.active_count() <= antes + 1
