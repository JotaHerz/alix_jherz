"""T14: enlaces, correos y rutas de derechos y suscripción, con repositorio falso (REQ-3.5, 5.9, 5.10, 8.1)."""
from datetime import datetime, timedelta, timezone

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app.api import admin, publico
from app.config import config
from app.db.repositorio_admin import SecretoFaltante, SolicitudSinConfirmar, SolicitudYaResuelta
from app.main import crear_app
from app.notificaciones import outbox
from app.notificaciones.correo import TEXTO_ELIMINAR, DatosSolicitud, correo_admin_derechos, correo_confirmar_derechos
from app.seguridad import sesion_admin
from app.seguridad.enlaces import VIGENCIA_CONFIRMACION_DIAS, firmar, verificar
from app.seguridad.limite import LimitadorPorIP

ID = "11111111-1111-1111-1111-111111111111"
SOLICITUD = "33333333-3333-3333-3333-333333333333"
CREADO = datetime(2026, 11, 5, tzinfo=timezone.utc)
DATOS = DatosSolicitud(solicitud_id=SOLICITUD, correo="ana@empresa.co", tipo="consulta", detalle="<b>Quiero ver</b> mis datos",
                       creado=CREADO, diagnostico_id=ID)
CUERPO = {"correo": "ana@empresa.co", "tipo": "supresion", "detalle": "Por favor\nborren mis datos"}
PAGINAS = [("derechos/confirmar", "derechos", SOLICITUD), ("derechos/eliminar", "eliminar", ID), ("contenido/confirmar", "contenido", ID)]


class RepoFalso:
    def __init__(self):
        self.llamadas: list[tuple] = []
        self.contenido_confirmado = True

    def crear_solicitud(self, correo, tipo, detalle):
        self.llamadas.append(("crear", correo, tipo, detalle))

    def confirmar_solicitud(self, solicitud_id):
        self.llamadas.append(("confirmar", solicitud_id))

    def solicitar_supresion_por_enlace(self, diagnostico_id):
        self.llamadas.append(("eliminar", diagnostico_id))

    def confirmar_contenido(self, diagnostico_id):
        self.llamadas.append(("contenido", diagnostico_id))
        return self.contenido_confirmado


class AdminFalso:
    def __init__(self):
        self.error = None
        self.resueltas = []

    def solicitudes(self):
        return [{"id": SOLICITUD, "correo": "ana@empresa.co", "tipo": "supresion", "detalle": "<script>x</script>",
                 "estado": "pendiente", "creado": CREADO, "confirmada": CREADO, "resuelto": None, "resuelto_por": None}]

    def resolver(self, solicitud_id, resuelto_por):
        if self.error:
            raise self.error
        self.resueltas.append((solicitud_id, resuelto_por))
        return {"estado": "atendida", "organizaciones_eliminadas": [], "organizaciones_conservadas": ["org-con-plan"], "citas_por_cancelar": []}


@pytest.fixture(autouse=True)
def _configuracion(monkeypatch):
    monkeypatch.setattr(config, "enlaces_secreto", "secreto")
    monkeypatch.setattr(config, "alix_url_publica", "https://api.ejemplo.co")
    monkeypatch.setattr(config, "admin_correo", "admin@ejemplo.co")
    monkeypatch.setattr(config, "admin_hash", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash("clave"))
    monkeypatch.setattr(config, "sesion_secreto", "s" * 40)
    sesion_admin.olvidar_revocadas()


@pytest.fixture
def repo():
    return RepoFalso()


@pytest.fixture
def repo_admin():
    return AdminFalso()


@pytest.fixture
def limitador():
    return LimitadorPorIP(20, 3600)


@pytest.fixture
def cliente(repo, repo_admin, limitador):
    aplicacion = crear_app(habilitar_consola=False)
    aplicacion.dependency_overrides[publico.obtener_repositorio] = lambda: repo
    aplicacion.dependency_overrides[publico.obtener_limitador] = lambda: limitador
    aplicacion.dependency_overrides[admin.obtener_repositorio] = lambda: repo_admin
    aplicacion.dependency_overrides[admin.obtener_limitador_login] = lambda: LimitadorPorIP(5, 900)
    return TestClient(aplicacion, base_url="https://testserver")


@pytest.fixture
def con_sesion(cliente):
    assert cliente.post("/admin/login", data={"contrasena": "clave"}, follow_redirects=False).status_code == 303
    return cliente


def _token(proposito: str, recurso: str, expira: datetime | None = None) -> str:
    return firmar(proposito, recurso, expira or datetime.now(timezone.utc) + timedelta(days=1))


# --- POST /publico/derechos ---------------------------------------------------------------------
def test_la_solicitud_responde_igual_y_llega_al_repositorio(cliente, repo):
    respuesta = cliente.post("/publico/derechos", json=CUERPO)
    assert respuesta.status_code == 202
    assert "Si ese correo" in respuesta.json()["mensaje"]
    assert repo.llamadas == [("crear", "ana@empresa.co", "supresion", "Por favor\nborren mis datos")]


def test_la_respuesta_no_cambia_con_otro_correo(cliente):
    una = cliente.post("/publico/derechos", json=CUERPO)
    otra = cliente.post("/publico/derechos", json={**CUERPO, "correo": "nadie@otro.co"})
    assert (una.status_code, una.text) == (otra.status_code, otra.text)


def test_el_detalle_es_opcional(cliente, repo):
    assert cliente.post("/publico/derechos", json={"correo": "a@b.co", "tipo": "consulta"}).status_code == 202
    assert repo.llamadas == [("crear", "a@b.co", "consulta", None)]


@pytest.mark.parametrize("cuerpo", [
    {**CUERPO, "correo": "no-es-correo"}, {**CUERPO, "tipo": "borrar_todo"}, {"tipo": "consulta"}, {**CUERPO, "extra": 1},
    {**CUERPO, "detalle": "x" * 2001}, {**CUERPO, "detalle": "con\x00nulo"},
])
def test_datos_invalidos_dan_422_y_no_crean_nada(cliente, repo, cuerpo):
    assert cliente.post("/publico/derechos", json=cuerpo).status_code == 422
    assert repo.llamadas == []


def test_un_cuerpo_que_no_es_json_da_422(cliente):
    assert cliente.post("/publico/derechos", content=b"{no").status_code == 422


def test_la_solicitud_tiene_limite_por_ip(cliente, limitador):
    limitador.maximo = 1
    assert cliente.post("/publico/derechos", json=CUERPO).status_code == 202
    assert cliente.post("/publico/derechos", json=CUERPO).status_code == 429


# --- Los GET no cambian nada; los POST sí ----------------------------------------------------------
@pytest.mark.parametrize("ruta, proposito, recurso", PAGINAS)
def test_el_get_solo_muestra_la_pagina(cliente, repo, ruta, proposito, recurso):
    respuesta = cliente.get(f"/publico/{ruta}/{_token(proposito, recurso)}")
    assert respuesta.status_code == 200 and 'method="post"' in respuesta.text
    assert respuesta.headers["cache-control"] == "no-store" and "noindex" in respuesta.headers["x-robots-tag"]
    assert repo.llamadas == []


@pytest.mark.parametrize("ruta, proposito, recurso", PAGINAS)
@pytest.mark.parametrize("metodo", ["get", "post"])
def test_enlace_alterado_vencido_o_de_otro_proposito_se_rechaza(cliente, repo, ruta, proposito, recurso, metodo):
    vencido = _token(proposito, recurso, datetime.now(timezone.utc) - timedelta(seconds=5))
    for token in ("no-valido", vencido, _token("detener", recurso)):
        respuesta = getattr(cliente, metodo)(f"/publico/{ruta}/{token}")
        assert respuesta.status_code == 400 and "<form" not in respuesta.text
    assert repo.llamadas == []


@pytest.mark.parametrize("ruta, proposito, recurso, esperado", [
    ("derechos/confirmar", "derechos", SOLICITUD, ("confirmar", SOLICITUD)),
    ("derechos/eliminar", "eliminar", ID, ("eliminar", ID)),
    ("contenido/confirmar", "contenido", ID, ("contenido", ID)),
])
def test_el_post_hace_el_cambio_sin_mostrar_otro_boton(cliente, repo, ruta, proposito, recurso, esperado):
    respuesta = cliente.post(f"/publico/{ruta}/{_token(proposito, recurso)}")
    assert respuesta.status_code == 200 and "<form" not in respuesta.text
    assert repo.llamadas == [esperado]


def test_si_la_suscripcion_no_procede_no_dice_que_quedo_confirmada(cliente, repo):
    repo.contenido_confirmado = False
    respuesta = cliente.post(f"/publico/contenido/confirmar/{_token('contenido', ID)}")
    assert respuesta.status_code == 200 and "No pudimos confirmar" in respuesta.text


# --- Correos -----------------------------------------------------------------------------------------
def test_el_correo_de_confirmacion_lleva_enlace_de_7_dias_y_los_avisos():
    mensaje = correo_confirmar_derechos(DATOS)
    assert mensaje.para == "ana@empresa.co" and "Si no lo solicitó" in mensaje.html and TEXTO_ELIMINAR in mensaje.html
    token = mensaje.html.split("/publico/derechos/confirmar/")[1].split('"')[0]
    limite = CREADO + timedelta(days=VIGENCIA_CONFIRMACION_DIAS)
    assert VIGENCIA_CONFIRMACION_DIAS == 7
    assert verificar(token, "derechos", limite - timedelta(seconds=1)) == SOLICITUD
    with pytest.raises(Exception):
        verificar(token, "derechos", limite)
    eliminar = mensaje.html.split("/publico/derechos/eliminar/")[1].split('"')[0]
    assert verificar(eliminar, "eliminar", CREADO) == ID


def test_el_correo_de_confirmacion_es_identico_en_cada_reintento():
    assert correo_confirmar_derechos(DATOS) == correo_confirmar_derechos(DATOS)


def test_el_correo_al_administrador_remite_a_admin_sin_copiar_la_solicitud():
    """T20: esa copia quedaría fuera del alcance de una supresión. El escapado se prueba en la vista de /admin."""
    mensaje = correo_admin_derechos(DATOS)
    assert mensaje.para == "admin@ejemplo.co" and "ana@empresa.co" not in mensaje.asunto
    assert "ana@empresa.co" not in mensaje.html and "Quiero" not in mensaje.html and SOLICITUD in mensaje.html


class RepoOutbox:
    def __init__(self, datos):
        self.datos = datos
        self.trabajo = None
        self.omitidos, self.enviados = [], []

    def reservar_trabajo(self):
        trabajo, self.trabajo = self.trabajo, None
        return trabajo

    def datos_solicitud(self, solicitud_id):
        return self.datos

    def marcar_omitido(self, trabajo_id):
        self.omitidos.append(trabajo_id)

    def marcar_enviado(self, trabajo, referencia):
        self.enviados.append(trabajo["id"])


class Proveedor:
    def __init__(self):
        self.mensajes = []

    def enviar(self, mensaje, clave):
        self.mensajes.append(mensaje)
        return "ref"


@pytest.mark.parametrize("tipo, para", [("confirmar_derechos", "ana@empresa.co"), ("notificar_derechos", "admin@ejemplo.co")])
def test_la_cola_envia_los_correos_de_derechos(tipo, para):
    repo, proveedor = RepoOutbox(DATOS), Proveedor()
    repo.trabajo = {"id": 1, "tipo": tipo, "payload": {"solicitud_id": SOLICITUD}, "intentos": 0}
    assert outbox.procesar_siguiente(repo, proveedor)
    assert proveedor.mensajes[0].para == para and repo.enviados == [1]


@pytest.mark.parametrize("tipo", ["confirmar_derechos", "notificar_derechos"])
@pytest.mark.parametrize("datos", [None, DatosSolicitud(SOLICITUD, None, "consulta", None, CREADO, None)])
def test_tras_una_supresion_la_cola_no_envia_nada(tipo, datos):
    repo, proveedor = RepoOutbox(datos), Proveedor()
    repo.trabajo = {"id": 2, "tipo": tipo, "payload": {"solicitud_id": SOLICITUD}, "intentos": 0}
    assert outbox.procesar_siguiente(repo, proveedor)
    assert proveedor.mensajes == [] and repo.omitidos == [2]


# --- /admin/derechos ----------------------------------------------------------------------------------
@pytest.mark.parametrize("metodo, ruta", [("GET", "/admin/derechos"), ("GET", "/admin/derechos/ver"),
                                          ("POST", f"/admin/derechos/{SOLICITUD}/resolver")])
def test_sin_sesion_da_401(cliente, repo_admin, metodo, ruta):
    assert cliente.request(metodo, ruta).status_code == 401 and repo_admin.resueltas == []


def test_la_vista_escapa_el_detalle_y_ofrece_resolver(con_sesion):
    html = con_sesion.get("/admin/derechos/ver").text
    assert "<script>x" not in html and "&lt;script&gt;x" in html
    assert f'action="/admin/derechos/{SOLICITUD}/resolver"' in html


def test_resolver_registra_quien_lo_hizo_y_avisa_lo_conservado(con_sesion, repo_admin):
    respuesta = con_sesion.post(f"/admin/derechos/{SOLICITUD}/resolver")
    assert respuesta.status_code == 200 and repo_admin.resueltas == [(SOLICITUD, "admin@ejemplo.co")]
    assert respuesta.json()["organizaciones_conservadas"] == ["org-con-plan"]


def test_resolver_desde_el_navegador_muestra_lo_conservado_en_vez_de_perderlo(con_sesion):
    """El caso sin nada que revisar, que sí redirige, está en `test_seguridad_t20.py`."""
    respuesta = con_sesion.post(f"/admin/derechos/{SOLICITUD}/resolver", headers={"Accept": "text/html"}, follow_redirects=False)
    assert respuesta.status_code == 200 and "org-con-plan" in respuesta.text


@pytest.mark.parametrize("error, codigo", [(LookupError(), 404), (SolicitudYaResuelta(), 409), (SolicitudSinConfirmar(), 409),
                                           (SecretoFaltante(), 503)])
def test_errores_al_resolver(con_sesion, repo_admin, error, codigo):
    repo_admin.error = error
    assert con_sesion.post(f"/admin/derechos/{SOLICITUD}/resolver").status_code == codigo
