"""T20: hallazgos de la revisión de seguridad y datos personales, sin base de datos. Lo de Postgres está en `test_seguridad_t20_db.py`."""
import logging
import socket
import subprocess
import sys
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api import admin, publico
from app.config import RAIZ, config
from app.main import crear_app
from app.notificaciones import outbox, worker
from app.notificaciones.correo import (
    DatosEnvio, DatosSolicitud, correo_admin, correo_admin_derechos, correo_confirmar_derechos, correo_informe,
    correo_recordatorio, firma_webhook_valida, pagina_enlace,
)
from app.seguridad import sesion_admin
from app.seguridad.enlaces import firmar
from app.seguridad.limite import LimitadorPorIP, ip_cliente
from app.seguridad.logs import FiltroTokens

ID = "6b1f0c58-3a55-4d0e-9d7e-0f6f6f0a1b2c"
CREADO = datetime(2026, 11, 5, tzinfo=timezone.utc)
CORREO = "ana@empresa.co"
DETALLE = "mi cédula es 123456"
RUTAS_CON_TOKEN = [("envios/detener", "detener"), ("agendar", "agendar"), ("derechos/confirmar", "derechos"),
                   ("derechos/eliminar", "eliminar"), ("contenido/confirmar", "contenido")]


@pytest.fixture(autouse=True)
def _configuracion(monkeypatch):
    monkeypatch.setattr(config, "enlaces_secreto", "secreto-de-prueba")
    monkeypatch.setattr(config, "alix_url_publica", "https://api.ejemplo.co")
    monkeypatch.setattr(config, "alix_url_landing", "https://www.ejemplo.co")
    monkeypatch.setattr(config, "admin_correo", "admin@ejemplo.co")


def _datos(**cambios) -> DatosEnvio:
    base = dict(diagnostico_id=ID, correo=CORREO, nombre="Ana Ruiz", organizacion="Empresa SAS", cargo="Gerente de Área",
                ciudad="Bogotá", telefono="3001234567", sector="salud", indice=37, lead_score_inicial=64,
                estado_agenda="sin_agendar", creado=CREADO,
                resultado={"nombre_nivel": "Exploratorio", "recomendacion_plan": {
                    "recomendado": "profesional", "opciones": [{"plan": "profesional", "nombre": "Profesional"}]}},
                acepta_contenido=False, contenido_confirmado=False, envios_detenidos=False, mas_reciente=True)
    return DatosEnvio(**{**base, **cambios})


SOLICITUD = DatosSolicitud(solicitud_id=ID, correo=CORREO, tipo="consulta", detalle=DETALLE, creado=CREADO, diagnostico_id=ID)


# --- Logs: ni datos personales ni tokens ----------------------------------------------------------
class RepoFalso:
    def __getattr__(self, _nombre):
        return lambda *_a, **_k: True


@pytest.fixture
def cliente():
    aplicacion = crear_app()
    aplicacion.dependency_overrides[publico.obtener_repositorio] = RepoFalso
    aplicacion.dependency_overrides[publico.obtener_limitador] = lambda: LimitadorPorIP(1000, 60)
    return TestClient(aplicacion)


@pytest.mark.parametrize("ruta, proposito", RUTAS_CON_TOKEN)
@pytest.mark.parametrize("metodo", ["get", "post"])
def test_las_rutas_con_token_no_dejan_token_ni_datos_en_los_logs(cliente, caplog, ruta, proposito, metodo):
    token = firmar(proposito, ID, datetime.now(timezone.utc) + timedelta(days=1))
    with caplog.at_level(logging.DEBUG):
        respuesta = getattr(cliente, metodo)(f"/publico/{ruta}/{token}", follow_redirects=False)
    assert respuesta.status_code in (200, 303)
    # httpx registra la URL de la petición: es el cliente de esta prueba, no la aplicación.
    registros = [r.getMessage() for r in caplog.records if not r.name.startswith("httpx")]
    assert not [m for m in registros if token in m or CORREO in m or "Ana Ruiz" in m]


def test_una_solicitud_de_derechos_no_deja_correo_ni_detalle_en_los_logs(cliente, caplog):
    with caplog.at_level(logging.DEBUG):
        assert cliente.post("/publico/derechos", json={"correo": CORREO, "tipo": "consulta", "detalle": DETALLE}).status_code == 202
    assert not [r for r in caplog.records if CORREO in r.getMessage() or DETALLE in r.getMessage()]


def test_el_filtro_enmascara_el_token_de_cada_ruta():
    for ruta, _ in RUTAS_CON_TOKEN:
        registro = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                                     ("1.2.3.4", "GET", f"/publico/{ruta}/abc.def?x=1", "1.1", 200), None)
        assert FiltroTokens().filter(registro) is True
        assert "abc.def" not in registro.getMessage() and f"/publico/{ruta}/***" in registro.getMessage()


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _uvicorn_real(*argumentos: str) -> str:
    """El access log no pasa por TestClient: esto levanta el proceso real, como en el contenedor. Devuelve lo que imprimió."""
    puerto = _puerto_libre()
    proceso = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(puerto), "--workers", "1", *argumentos],
        cwd=RAIZ / "backend", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    try:
        for _ in range(150):
            try:
                httpx.get(f"http://127.0.0.1:{puerto}/publico/salud", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        else:
            raise AssertionError("uvicorn no arrancó")
        assert httpx.get(f"http://127.0.0.1:{puerto}/publico/agendar/token-secreto.abc", timeout=5).status_code == 400
    finally:
        proceso.terminate()
    return proceso.communicate(timeout=20)[0]


def test_uvicorn_con_registro_de_accesos_no_imprime_el_token():
    """El caso peligroso: que en Render el comando de arranque pierda `--no-access-log`. La ruta sí se registra, enmascarada."""
    salida = _uvicorn_real()
    assert "token-secreto" not in salida
    assert "/publico/agendar/***" in salida


def test_uvicorn_con_el_comando_del_contenedor_no_imprime_la_ruta():
    salida = _uvicorn_real("--no-access-log")
    assert "token-secreto" not in salida and "/publico/agendar" not in salida


def test_el_contenedor_arranca_sin_registro_de_accesos():
    cmd = [linea for linea in (RAIZ / "Dockerfile").read_text(encoding="utf-8").splitlines() if linea.startswith("CMD")][-1]
    assert "--no-access-log" in cmd


# --- Canal de derechos (REQ-8.1) ------------------------------------------------------------------
@pytest.mark.parametrize("armar", [lambda: correo_informe(_datos(), b"%PDF"), lambda: correo_recordatorio(_datos()),
                                   lambda: correo_confirmar_derechos(SOLICITUD)], ids=["informe", "recordatorio", "confirmar_derechos"])
def test_cada_correo_al_titular_indica_el_canal_de_derechos_y_la_politica(armar):
    html = armar().html
    assert "https://www.ejemplo.co/derechos" in html
    assert "https://www.ejemplo.co/politica-datos" in html


def test_los_correos_al_administrador_no_llevan_el_canal_del_titular():
    assert "/derechos\"" not in correo_admin(_datos()).html


def test_las_paginas_de_enlaces_llevan_la_politica_y_el_contacto():
    html = pagina_enlace("Título", "Texto")
    assert "https://www.ejemplo.co/politica-datos" in html and "soluciones@jherz.tech" in html


# --- Lo que sale hacia el administrador (REQ-7.2) ---------------------------------------------------
def test_la_notificacion_no_copia_contacto_que_req_7_2_no_pide():
    html = correo_admin(_datos()).html
    for dato in (CORREO, "3001234567", "Gerente de Área", "Bogotá"):
        assert dato not in html
    assert "/admin/" in html


def test_el_aviso_de_no_entregado_remite_a_admin_para_el_contacto():
    html = correo_admin(_datos(), motivo="informe_no_entregado").html
    assert CORREO not in html and "3001234567" not in html and f"https://api.ejemplo.co/admin/diagnosticos/{ID}/ver" in html


def test_las_notificaciones_llevan_la_ruta_completa_de_admin():
    assert f"https://api.ejemplo.co/admin/diagnosticos/{ID}/ver" in correo_admin(_datos()).html
    assert "https://api.ejemplo.co/admin/derechos/ver" in correo_admin_derechos(SOLICITUD).html


def test_la_notificacion_de_derechos_no_copia_correo_ni_detalle():
    html = correo_admin_derechos(SOLICITUD).html
    assert CORREO not in html and DETALLE not in html and "/admin/derechos/ver" in html


# --- Supresión pendiente ---------------------------------------------------------------------------
def test_no_se_arma_el_informe_con_una_supresion_pendiente():
    class Repo:
        def datos_envio(self, _id):
            return _datos(supresion_pendiente=True)

    def no_debe_generarse(*_a, **_k):
        raise AssertionError("no debe generar el PDF")

    assert outbox._armar({"tipo": "enviar_informe", "payload": {"diagnostico_id": ID}}, Repo(), no_debe_generarse) is None


def test_detener_los_envios_no_bloquea_un_informe_que_se_pide_de_nuevo():
    """REQ-6.4 solo habla del recordatorio y del contenido."""
    class Repo:
        def datos_envio(self, _id):
            return _datos(envios_detenidos=True)

    mensaje = outbox._armar({"tipo": "enviar_informe", "payload": {"diagnostico_id": ID}}, Repo(), lambda *_a, **_k: b"%PDF")
    assert mensaje is not None and mensaje.para == CORREO


# --- Texto para engañar a un tercero en el correo ----------------------------------------------------
REGISTRO = {"correo": CORREO, "nombre": "Ana Ruiz", "organizacion": "Empresa SAS", "cargo": "Gerente", "ciudad": "Bogotá"}


@pytest.mark.parametrize("campo", ["nombre", "organizacion", "cargo", "ciudad"])
@pytest.mark.parametrize("texto", ["URGENTE entre a https://evil.example/login", "HTTP://EVIL.EXAMPLE", "vaya a www.evil.example"])
def test_el_registro_rechaza_enlaces_en_los_campos_de_texto(campo, texto):
    with pytest.raises(ValidationError) as error:
        publico.Registro.model_validate({**REGISTRO, campo: texto})
    assert error.value.errors()[0]["type"] == "texto" and "enlaces" in error.value.errors()[0]["msg"]


@pytest.mark.parametrize("armar", [lambda: correo_informe(_datos(nombre="URGENTE entre a evil.com"), b"%PDF"),
                                   lambda: correo_recordatorio(_datos(nombre="URGENTE entre a evil.com"))],
                         ids=["informe", "recordatorio"])
def test_el_nombre_sin_verificar_no_llega_al_correo_del_titular(armar):
    """C27: cualquiera puede escribir un correo ajeno. El texto de ese tercero no debe llegar firmado por JHERZ."""
    html = armar().html
    assert "evil.com" not in html and "Hola:" in html


@pytest.mark.parametrize("texto", ["https：／／evil.example", "ｗｗｗ.evil.example"])
def test_el_ancho_completo_no_salta_el_filtro_de_enlaces(texto):
    with pytest.raises(ValidationError):
        publico.Registro.model_validate({**REGISTRO, "organizacion": texto})


@pytest.mark.parametrize("nombre", ["Dr. Juan Pérez", "J.Pérez", "María-José O'Neil", "Ma.Cristina Ruiz", "José M. Ángel",
                                    "DR.JUAN PEREZ", "ING.CARLOS RUIZ", "dr.juan perez", "ana.maria lopez", "María.josé"])
def test_los_nombres_reales_siguen_pasando(nombre):
    assert publico.Registro.model_validate({**REGISTRO, "nombre": nombre}).nombre == nombre


@pytest.mark.parametrize("cargo", ["Ing.de sistemas", "Jefe de Dpto.de Sistemas", "Coord.de proyectos", "GTE.COMERCIAL", "Aux.contable"])
def test_los_cargos_abreviados_siguen_pasando(cargo):
    assert publico.Registro.model_validate({**REGISTRO, "cargo": cargo}).cargo == cargo


@pytest.mark.parametrize("ciudad", ["STA.MARTA", "Sta.marta", "Cali.valle", "medellin.ant", "Bogotá D.C."])
def test_las_ciudades_abreviadas_siguen_pasando(ciudad):
    assert publico.Registro.model_validate({**REGISTRO, "ciudad": ciudad}).ciudad == ciudad


@pytest.mark.parametrize("organizacion", ["Jherz.tech", "Inversiones S.A.S.", "Empresa Ltda."])
def test_una_organizacion_puede_llamarse_como_un_dominio(organizacion):
    assert publico.Registro.model_validate({**REGISTRO, "organizacion": organizacion}).organizacion == organizacion


# --- Límites ---------------------------------------------------------------------------------------
def test_ipv6_de_una_misma_red_64_comparte_contador():
    a = ip_cliente(["2001:db8:1:2:aaaa::1"], 1, None)
    b = ip_cliente(["2001:db8:1:2:bbbb::2"], 1, None)
    assert a == b and a != ip_cliente(["2001:db8:1:3::1"], 1, None)


def test_ipv4_e_ipv4_mapeada_cuentan_igual():
    assert ip_cliente(["::ffff:1.2.3.4"], 1, None) == ip_cliente(["1.2.3.4"], 1, None) == "1.2.3.4"


def test_ipv6_de_la_conexion_tambien_se_agrupa():
    assert ip_cliente([], 1, "2001:db8:1:2::1") == ip_cliente([], 1, "2001:db8:1:2::2")


def test_ip_de_conexion_que_no_es_ip_se_conserva():
    assert ip_cliente([], 1, "testclient") == "testclient"


def test_la_verificacion_de_contrasena_tiene_tope_de_concurrencia(monkeypatch):
    """Cada verificación argon2 reserva 64 MiB: sin tope, peticiones simultáneas tumban el contenedor."""
    actuales, maximo, candado = [0], [0], threading.Lock()

    def verificar_lento(_hash, _contrasena):
        with candado:
            actuales[0] += 1
            maximo[0] = max(maximo[0], actuales[0])
        time.sleep(0.03)
        with candado:
            actuales[0] -= 1
        return True

    monkeypatch.setattr(sesion_admin, "_verificador", type("V", (), {"verify": staticmethod(verificar_lento)}))
    hilos = [threading.Thread(target=sesion_admin.contrasena_valida, args=("x",)) for _ in range(12)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert 1 <= maximo[0] <= sesion_admin.MAX_VERIFICACIONES_SIMULTANEAS


def _llenar_semaforo(monkeypatch):
    lleno = threading.BoundedSemaphore(1)
    lleno.acquire()
    monkeypatch.setattr(sesion_admin, "_verificaciones", lleno)
    monkeypatch.setattr(sesion_admin, "ESPERA_VERIFICACION_SEGUNDOS", 0.01)


def test_con_las_verificaciones_ocupadas_no_se_queda_esperando_sin_fin(monkeypatch):
    """Esperar sin tope ocuparía los hilos que comparten el registro público y el health check."""
    _llenar_semaforo(monkeypatch)
    with pytest.raises(sesion_admin.VerificacionOcupada):
        sesion_admin.contrasena_valida("x")


def test_el_semaforo_se_libera_aunque_la_contrasena_sea_incorrecta(monkeypatch):
    monkeypatch.setattr(config, "admin_hash", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash("clave"))
    for _ in range(sesion_admin.MAX_VERIFICACIONES_SIMULTANEAS + 3):
        assert sesion_admin.contrasena_valida("mala") is False


def test_login_con_las_verificaciones_ocupadas_responde_503(cliente_admin, monkeypatch):
    _llenar_semaforo(monkeypatch)
    respuesta = cliente_admin.post("/admin/login", data={"contrasena": "clave"})
    assert respuesta.status_code == 503 and "Retry-After" in respuesta.headers


# --- Errores 500 que se podían provocar desde fuera --------------------------------------------------
@pytest.fixture
def cliente_admin(monkeypatch):
    monkeypatch.setattr(config, "admin_hash", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash("clave"))
    monkeypatch.setattr(config, "sesion_secreto", "s" * 40)
    aplicacion = crear_app()
    aplicacion.dependency_overrides[admin.obtener_limitador_login] = lambda: LimitadorPorIP(1000, 60)
    return TestClient(aplicacion, raise_server_exceptions=False)


def test_login_con_demasiados_campos_no_es_un_error_del_servidor(cliente_admin):
    respuesta = cliente_admin.post("/admin/login", content="a=1&b=2&c=3&d=4&e=5&f=6&g=7",
                                   headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert respuesta.status_code == 401


def test_una_marca_de_tiempo_enorme_en_el_webhook_es_firma_invalida():
    secreto = "whsec_" + "QUJD"
    assert firma_webhook_valida(b"{}", "id", "9" * 400, "v1,xxx", secreto) is False


def test_el_webhook_con_marca_enorme_responde_401(monkeypatch):
    monkeypatch.setattr(config, "resend_webhook_secret", "whsec_QUJD")
    cliente = TestClient(crear_app(), raise_server_exceptions=False)
    respuesta = cliente.post("/publico/correo/webhook", content=b"{}",
                             headers={"svix-id": "i", "svix-timestamp": "9" * 400, "svix-signature": "v1,x"})
    assert respuesta.status_code == 401


# --- Configuración ---------------------------------------------------------------------------------
def test_el_worker_no_arranca_con_un_secreto_de_enlaces_corto(monkeypatch):
    monkeypatch.setattr(config, "resend_api_key", "re_x")
    monkeypatch.setattr(config, "enlaces_secreto", "corto")
    with pytest.raises(RuntimeError, match="ENLACES_SECRETO"):
        worker.crear_worker()


# --- Aviso de la supresión en el navegador -------------------------------------------------------------
class AdminFalso:
    def __init__(self, resultado):
        self.resultado = resultado

    def resolver(self, _id, _por):
        return self.resultado


class _RepoVista(AdminFalso):
    def solicitudes(self):
        return []


def _resolver_en_navegador(cliente_admin, resultado):
    cliente_admin.app.dependency_overrides[admin.obtener_repositorio] = lambda: _RepoVista(resultado)
    return cliente_admin.post(f"/admin/derechos/{ID}/resolver", follow_redirects=False,    # la cookie es Secure y la prueba va por http
                              headers={"Accept": "text/html", "Cookie": f"{sesion_admin.COOKIE}={sesion_admin.crear()}"})


def test_el_navegador_ve_que_organizacion_y_cita_hay_que_revisar(cliente_admin):
    respuesta = _resolver_en_navegador(cliente_admin, {
        "estado": "atendida", "organizaciones_eliminadas": [], "organizaciones_conservadas": ["org-con-plan"],
        "citas_por_cancelar": [{"proveedor_ref": "uid-cal-1", "inicio": CREADO + timedelta(days=3)}]})
    assert respuesta.status_code == 200
    assert "org-con-plan" in respuesta.text and "uid-cal-1" in respuesta.text


def test_la_hora_de_la_cita_se_muestra_en_colombia(cliente_admin):
    respuesta = _resolver_en_navegador(cliente_admin, {
        "estado": "atendida", "organizaciones_eliminadas": [], "organizaciones_conservadas": [],
        "citas_por_cancelar": [{"proveedor_ref": "uid-cal-1", "inicio": datetime(2026, 11, 8, 15, 0, tzinfo=timezone.utc)}]})
    assert "2026-11-08 10:00 COT" in respuesta.text


def test_una_supresion_pendiente_muestra_antes_de_aprobar_lo_que_quedara_por_revisar(cliente_admin):
    """Así el aviso no depende de una respuesta que un doble clic o una recarga pueden perder."""
    class Repo:
        def solicitudes(self):
            return [{"id": ID, "correo": CORREO, "tipo": "supresion", "detalle": None, "estado": "pendiente", "creado": CREADO,
                     "confirmada": CREADO, "resuelto": None, "resuelto_por": None,
                     "citas_por_cancelar": [{"proveedor_ref": "uid-cal-9", "inicio": None}], "organizaciones_con_plan": ["org-9"]}]

    cliente_admin.app.dependency_overrides[admin.obtener_repositorio] = Repo
    respuesta = cliente_admin.get("/admin/derechos/ver", headers={"Cookie": f"{sesion_admin.COOKIE}={sesion_admin.crear()}"})
    assert "uid-cal-9" in respuesta.text and "org-9" in respuesta.text


def test_sin_nada_que_revisar_el_navegador_vuelve_a_la_lista(cliente_admin):
    respuesta = _resolver_en_navegador(cliente_admin, {
        "estado": "atendida", "organizaciones_eliminadas": [], "organizaciones_conservadas": [], "citas_por_cancelar": []})
    assert respuesta.status_code == 303 and respuesta.headers["location"] == "/admin/derechos/ver"
