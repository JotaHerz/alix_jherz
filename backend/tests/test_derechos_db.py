"""T14: derechos, suscripción y supresión contra Postgres real (`pytest -m db`) (REQ-3.5, 8.1, 8.2). [VALIDAR LEGAL D8]"""
import uuid
from dataclasses import replace

import psycopg
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app.api import admin, publico
from app.config import config
from app.main import crear_app
from app.notificaciones import outbox
from app.seguridad import sesion_admin
from app.seguridad.limite import LimitadorPorIP
from app.db.repositorio_admin import (
    RepositorioAdmin, SecretoFaltante, SolicitudSinConfirmar, SolicitudYaResuelta, hash_correo,
)
from test_db_publico import (  # noqa: F401  (fixtures)
    Autorizacion, _ejecutar, _filas, _registro, base_migrada, repo, url,
)

pytestmark = pytest.mark.db

CORREO = "ana@empresa.co"
RASTROS = (CORREO, "Ana Ruiz", "Empresa SAS", "Gerente", "Bogotá", "Texto exacto de la finalidad")


@pytest.fixture(autouse=True)
def _secreto(monkeypatch):
    monkeypatch.setattr(config, "correo_hash_secreto", "secreto-del-hash")


@pytest.fixture
def admin_repo(url) -> RepositorioAdmin:
    return RepositorioAdmin(url)


def _diagnostico(repo, correo: str = CORREO, contenido: bool = True) -> str:
    autorizaciones = [Autorizacion("informe", "1.0", "Texto exacto de la finalidad 1", True),
                      Autorizacion("contenido", "1.0", "Texto exacto de la finalidad 2", contenido)]
    return repo.registrar(replace(_registro(correo=correo), autorizaciones=autorizaciones)).diagnostico_id


def _trabajos(url, tipo: str) -> list[dict]:
    return _filas(url, "SELECT payload FROM trabajos WHERE tipo = %s ORDER BY id", tipo)


def _solicitudes(url) -> list[dict]:
    return _filas(url, "SELECT * FROM solicitudes_titular ORDER BY creado")


def _rastros_en_toda_la_base(url) -> dict[str, list[str]]:
    """Recorre todas las tablas: una tabla o columna nueva con datos del titular haría fallar la prueba sola."""
    hallados: dict[str, list[str]] = {}
    tablas = _filas(url, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    for tabla in (f["tablename"] for f in tablas):
        texto = " ".join(f["t"] for f in _filas(url, f'SELECT t::text AS t FROM "{tabla}" t'))
        encontrados = [r for r in RASTROS if r.lower() in texto.lower()]
        if encontrados:
            hallados[tabla] = encontrados
    return hallados


def _solicitud_confirmada(repo, url, tipo: str = "supresion", detalle: str | None = "Quiero borrar: ana@empresa.co") -> str:
    repo.crear_solicitud(CORREO, tipo, detalle)
    solicitud = str(_filas(url, "SELECT id FROM solicitudes_titular ORDER BY creado DESC LIMIT 1")[0]["id"])
    repo.confirmar_solicitud(solicitud)
    return solicitud


# --- Crear la solicitud -----------------------------------------------------------------------------
def test_con_correo_conocido_crea_la_solicitud_y_encola_la_confirmacion_sin_datos_personales(repo, url):
    _diagnostico(repo)
    repo.crear_solicitud(CORREO, "consulta", "Detalle")
    s = _solicitudes(url)[0]
    assert s["correo"] == CORREO and s["tipo"] == "consulta" and s["confirmada"] is None
    assert _trabajos(url, "confirmar_derechos") == [{"payload": {"solicitud_id": str(s["id"])}}]


def test_con_correo_desconocido_no_guarda_ni_envia_nada(repo, url):
    repo.crear_solicitud("nadie@otro.co", "consulta", "Detalle")
    assert _solicitudes(url) == [] and _trabajos(url, "confirmar_derechos") == []


def test_el_correo_no_distingue_mayusculas(repo, url):
    _diagnostico(repo)
    repo.crear_solicitud("ANA@Empresa.CO", "consulta", None)
    assert len(_solicitudes(url)) == 1


def test_no_se_puede_inundar_un_buzon_con_confirmaciones(repo, url):
    _diagnostico(repo)
    for _ in range(5):
        repo.crear_solicitud(CORREO, "consulta", None)
    assert len(_solicitudes(url)) == 3 and len(_trabajos(url, "confirmar_derechos")) == 3


def test_datos_de_una_solicitud_incluyen_el_diagnostico_mas_reciente(repo, url):
    _diagnostico(repo)
    ultimo = _diagnostico(repo)
    repo.crear_solicitud(CORREO, "consulta", "Detalle")
    datos = repo.datos_solicitud(str(_solicitudes(url)[0]["id"]))
    assert datos.correo == CORREO and datos.tipo == "consulta" and datos.diagnostico_id == ultimo


# --- Confirmar ---------------------------------------------------------------------------------------
def test_sin_confirmar_no_llega_al_administrador(repo, admin_repo, url):
    _diagnostico(repo)
    repo.crear_solicitud(CORREO, "consulta", None)
    assert admin_repo.solicitudes() == [] and _trabajos(url, "notificar_derechos") == []


def test_confirmar_la_hace_llegar_una_sola_vez(repo, admin_repo, url):
    _diagnostico(repo)
    solicitud = _solicitud_confirmada(repo, url, "consulta")
    primera = _solicitudes(url)[0]["confirmada"]
    repo.confirmar_solicitud(solicitud)
    assert _solicitudes(url)[0]["confirmada"] == primera
    assert [str(s["id"]) for s in admin_repo.solicitudes()] == [solicitud]
    assert _trabajos(url, "notificar_derechos") == [{"payload": {"solicitud_id": solicitud}}]


def test_confirmar_no_verifica_el_correo_ni_toca_el_lead_score(repo, url):
    _diagnostico(repo)
    antes = _filas(url, "SELECT lead_score, lead_score_inicial FROM diagnosticos")
    _solicitud_confirmada(repo, url, "consulta")
    assert _filas(url, "SELECT correo_verificado FROM prospectos")[0]["correo_verificado"] is None
    assert _filas(url, "SELECT lead_score, lead_score_inicial FROM diagnosticos") == antes


@pytest.mark.parametrize("tipo, detenidos", [("supresion", True), ("consulta", False), ("actualizacion", False)])
def test_solo_confirmar_una_supresion_detiene_los_envios(repo, url, tipo, detenidos):
    _diagnostico(repo)
    _solicitud_confirmada(repo, url, tipo)
    assert (_filas(url, "SELECT envios_detenidos FROM prospectos")[0]["envios_detenidos"] is not None) is detenidos


def test_confirmar_una_solicitud_inexistente_no_hace_nada(repo, url):
    repo.confirmar_solicitud(str(uuid.uuid4()))
    assert _trabajos(url, "notificar_derechos") == []


# --- No lo solicité / eliminar mis datos ---------------------------------------------------------------
def test_eliminar_crea_la_solicitud_confirmada_y_detiene_sin_tocar_el_lead_score(repo, admin_repo, url):
    diagnostico = _diagnostico(repo)
    antes = _filas(url, "SELECT lead_score FROM diagnosticos")
    repo.solicitar_supresion_por_enlace(diagnostico)
    s = _solicitudes(url)[0]
    assert s["tipo"] == "supresion" and s["confirmada"] is not None and s["correo"] == CORREO
    prospecto = _filas(url, "SELECT envios_detenidos, correo_verificado FROM prospectos")[0]
    assert prospecto["envios_detenidos"] is not None and prospecto["correo_verificado"] is None
    assert _filas(url, "SELECT lead_score FROM diagnosticos") == antes
    assert len(admin_repo.solicitudes()) == 1 and len(_trabajos(url, "notificar_derechos")) == 1


def test_eliminar_dos_veces_crea_una_sola_solicitud(repo, url):
    diagnostico = _diagnostico(repo)
    repo.solicitar_supresion_por_enlace(diagnostico)
    repo.solicitar_supresion_por_enlace(diagnostico)
    assert len(_solicitudes(url)) == 1 and len(_trabajos(url, "notificar_derechos")) == 1


def test_eliminar_cuando_ya_no_hay_titular_no_hace_nada(repo, url):
    repo.solicitar_supresion_por_enlace(str(uuid.uuid4()))
    assert _solicitudes(url) == []


# --- Doble opt-in ------------------------------------------------------------------------------------
def test_sin_confirmar_suscripcion_no_hay_contenido(repo, url):
    _diagnostico(repo)
    assert _filas(url, "SELECT contenido_confirmado FROM prospectos")[0]["contenido_confirmado"] is None


def test_confirmar_suscripcion_verifica_y_suma_el_peso_guardado_una_sola_vez(repo, url):
    primero = _diagnostico(repo)
    otro = _diagnostico(repo)
    _ejecutar(url, "UPDATE diagnosticos SET lead_score_inicial = 40, lead_score = 40, peso_correo_verificado = 7 WHERE id = %s", primero)
    _ejecutar(url, "UPDATE diagnosticos SET lead_score_inicial = 50, lead_score = 50, peso_correo_verificado = 10 WHERE id = %s", otro)
    assert repo.confirmar_contenido(otro) is True
    assert repo.confirmar_contenido(otro) is True
    prospecto = _filas(url, "SELECT correo_verificado, contenido_confirmado FROM prospectos")[0]
    assert prospecto["correo_verificado"] is not None and prospecto["contenido_confirmado"] is not None
    filas = {str(f["id"]): f for f in _filas(url, "SELECT id, lead_score, lead_score_inicial FROM diagnosticos")}
    assert filas[primero]["lead_score"] == 47 and filas[primero]["lead_score_inicial"] == 40
    assert filas[otro]["lead_score"] == 60 and filas[otro]["lead_score_inicial"] == 50


def test_repetir_no_cambia_la_fecha_de_verificacion(repo, url):
    diagnostico = _diagnostico(repo)
    repo.confirmar_contenido(diagnostico)
    primera = _filas(url, "SELECT correo_verificado FROM prospectos")
    repo.confirmar_contenido(diagnostico)
    assert _filas(url, "SELECT correo_verificado FROM prospectos") == primera


def test_sin_haber_elegido_la_finalidad_2_no_se_confirma(repo, url):
    diagnostico = _diagnostico(repo, contenido=False)
    antes = _filas(url, "SELECT lead_score FROM diagnosticos")
    assert repo.confirmar_contenido(diagnostico) is False
    assert _filas(url, "SELECT contenido_confirmado, correo_verificado FROM prospectos")[0] == {
        "contenido_confirmado": None, "correo_verificado": None}
    assert _filas(url, "SELECT lead_score FROM diagnosticos") == antes


def test_con_los_envios_detenidos_no_se_confirma(repo, url):
    diagnostico = _diagnostico(repo)
    repo.detener_envios(diagnostico)
    assert repo.confirmar_contenido(diagnostico) is False
    assert _filas(url, "SELECT contenido_confirmado FROM prospectos")[0]["contenido_confirmado"] is None


def test_confirmar_suscripcion_de_un_diagnostico_sin_titular_es_falso(repo):
    assert repo.confirmar_contenido(str(uuid.uuid4())) is False


# --- Resolver ----------------------------------------------------------------------------------------
def test_una_consulta_se_atiende_sin_borrar_nada(repo, admin_repo, url):
    _diagnostico(repo)
    solicitud = _solicitud_confirmada(repo, url, "consulta")
    assert admin_repo.resolver(solicitud, "admin@ejemplo.co")["estado"] == "atendida"
    s = _solicitudes(url)[0]
    assert s["estado"] == "atendida" and s["resuelto_por"] == "admin@ejemplo.co" and s["resuelto"] is not None
    assert s["correo"] == CORREO and len(_filas(url, "SELECT id FROM prospectos")) == 1


def test_no_se_resuelve_sin_confirmar_ni_dos_veces(repo, admin_repo, url):
    _diagnostico(repo)
    repo.crear_solicitud(CORREO, "supresion", None)
    pendiente = str(_solicitudes(url)[0]["id"])
    with pytest.raises(SolicitudSinConfirmar):
        admin_repo.resolver(pendiente, "admin@ejemplo.co")
    assert len(_filas(url, "SELECT id FROM prospectos")) == 1
    repo.confirmar_solicitud(pendiente)
    admin_repo.resolver(pendiente, "admin@ejemplo.co")
    with pytest.raises(SolicitudYaResuelta):
        admin_repo.resolver(pendiente, "admin@ejemplo.co")


def test_resolver_una_inexistente_lanza_lookup(admin_repo):
    with pytest.raises(LookupError):
        admin_repo.resolver(str(uuid.uuid4()), "admin@ejemplo.co")


def test_sin_secreto_del_hash_no_se_borra_nada(repo, admin_repo, url, monkeypatch):
    _diagnostico(repo)
    solicitud = _solicitud_confirmada(repo, url)
    monkeypatch.setattr(config, "correo_hash_secreto", "")
    with pytest.raises(SecretoFaltante):
        admin_repo.resolver(solicitud, "admin@ejemplo.co")
    assert len(_filas(url, "SELECT id FROM prospectos")) == 1 and _solicitudes(url)[0]["correo"] == CORREO


# --- Supresión ---------------------------------------------------------------------------------------
def test_la_supresion_no_deja_datos_del_titular_en_ninguna_tabla(repo, admin_repo, url):
    _ejecutar(url, "DELETE FROM organizaciones")        # la limpieza entre pruebas no vacía esta tabla
    uno, dos = _diagnostico(repo), _diagnostico(repo)
    _ejecutar(url, "UPDATE trabajos SET ultimo_error = 'resend_500'")
    repo.crear_solicitud(CORREO, "consulta", "Soy Ana Ruiz, de Bogotá")     # otra solicitud del mismo titular
    solicitud = _solicitud_confirmada(repo, url)
    assert "prospectos" in _rastros_en_toda_la_base(url)                    # la prueba sí detecta

    admin_repo.resolver(solicitud, "admin@ejemplo.co")

    assert _rastros_en_toda_la_base(url) == {}
    assert _filas(url, "SELECT id FROM prospectos") == [] and _filas(url, "SELECT id FROM autorizaciones") == []
    assert _filas(url, "SELECT diagnostico_id FROM registros_diagnostico") == []
    for d in _filas(url, "SELECT id, prospecto_id, hash_cuerpo FROM diagnosticos"):
        assert str(d["id"]) in {uno, dos} and d["prospecto_id"] is None and d["hash_cuerpo"] is None


def test_la_supresion_conserva_el_hash_y_la_fecha_de_la_solicitud_atendida(repo, admin_repo, url):
    _diagnostico(repo)
    solicitud = _solicitud_confirmada(repo, url)
    admin_repo.resolver(solicitud, "admin@ejemplo.co")
    s = next(f for f in _solicitudes(url) if str(f["id"]) == solicitud)
    assert s["correo"] is None and s["detalle"] is None and s["estado"] == "atendida"
    assert s["correo_hash"] == hash_correo(CORREO) and s["resuelto"] is not None and s["creado"] is not None
    assert CORREO not in s["correo_hash"]


def test_el_hash_no_se_puede_recalcular_sin_el_secreto(monkeypatch):
    con_secreto = hash_correo(CORREO)
    monkeypatch.setattr(config, "correo_hash_secreto", "otro")
    assert hash_correo(CORREO) != con_secreto
    assert hash_correo(" ANA@empresa.co ") == hash_correo(CORREO)


def test_la_supresion_no_toca_a_otro_titular(repo, admin_repo, url):
    _diagnostico(repo)
    otro = _diagnostico(repo, "otra@empresa.co")
    admin_repo.resolver(_solicitud_confirmada(repo, url), "admin@ejemplo.co")
    assert [f["correo"] for f in _filas(url, "SELECT correo FROM prospectos")] == ["otra@empresa.co"]
    fila = _filas(url, "SELECT prospecto_id, hash_cuerpo FROM diagnosticos WHERE id = %s", otro)[0]
    assert fila["prospecto_id"] is not None and fila["hash_cuerpo"] is not None
    assert len(_filas(url, "SELECT diagnostico_id FROM registros_diagnostico")) == 1


def test_tras_la_supresion_la_cola_omite_lo_pendiente(repo, admin_repo, url):
    diagnostico = _diagnostico(repo)
    solicitud = _solicitud_confirmada(repo, url)
    admin_repo.resolver(solicitud, "admin@ejemplo.co")
    assert repo.datos_envio(diagnostico).correo is None
    assert repo.datos_solicitud(solicitud).correo is None


def test_el_titular_puede_volver_a_registrarse_despues(repo, admin_repo, url):
    _diagnostico(repo)
    admin_repo.resolver(_solicitud_confirmada(repo, url), "admin@ejemplo.co")
    _diagnostico(repo)
    assert len(_filas(url, "SELECT id FROM prospectos")) == 1


# --- Supresión de un diagnóstico convertido (decisión provisional, [VALIDAR LEGAL D8]) --------------------
def test_una_organizacion_sin_plan_se_borra_con_todo_lo_copiado(repo, admin_repo, url):
    _ejecutar(url, "DELETE FROM organizaciones")
    diagnostico = _diagnostico(repo)
    org = admin_repo.convertir(diagnostico, "admin@ejemplo.co")
    resultado = admin_repo.resolver(_solicitud_confirmada(repo, url), "admin@ejemplo.co")
    assert resultado["organizaciones_eliminadas"] == [org] and resultado["organizaciones_conservadas"] == []
    assert _filas(url, "SELECT id FROM organizaciones") == []
    assert _filas(url, "SELECT organizacion_id FROM respuestas_encuesta") == []
    fila = _filas(url, "SELECT organizacion_id, convertido_por FROM diagnosticos")[0]
    assert fila == {"organizacion_id": None, "convertido_por": None}
    assert _rastros_en_toda_la_base(url) == {}


def test_una_organizacion_con_plan_se_conserva_y_se_avisa(repo, admin_repo, url):
    _ejecutar(url, "DELETE FROM organizaciones")
    diagnostico = _diagnostico(repo)
    org = admin_repo.convertir(diagnostico, "admin@ejemplo.co")
    _ejecutar(url, "UPDATE organizaciones SET plan = 'profesional' WHERE id = %s", org)
    resultado = admin_repo.resolver(_solicitud_confirmada(repo, url), "admin@ejemplo.co")
    assert resultado["organizaciones_conservadas"] == [org] and resultado["organizaciones_eliminadas"] == []
    assert len(_filas(url, "SELECT organizacion_id FROM respuestas_encuesta WHERE organizacion_id = %s", org)) > 0
    assert list(_rastros_en_toda_la_base(url)) == ["organizaciones"]        # el contrato sigue; solo el nombre de la empresa
    assert _filas(url, "SELECT id FROM prospectos") == []


def test_una_supresion_que_falla_a_medias_no_deja_nada_a_medias(repo, admin_repo, url, monkeypatch):
    _diagnostico(repo)
    solicitud = _solicitud_confirmada(repo, url)
    monkeypatch.setattr("app.db.repositorio_admin._borrar_titular", lambda *a, **k: (_ for _ in ()).throw(psycopg.OperationalError("x")))
    with pytest.raises(psycopg.OperationalError):
        admin_repo.resolver(solicitud, "admin@ejemplo.co")
    assert len(_filas(url, "SELECT id FROM prospectos")) == 1 and _solicitudes(url)[0]["estado"] == "pendiente"


# --- De punta a punta: la API, la cola y Postgres reales; solo el proveedor de correo es falso ---------------
class Proveedor:
    def __init__(self):
        self.mensajes = []

    def enviar(self, mensaje, clave):
        self.mensajes.append(mensaje)
        return f"correo-{len(self.mensajes)}"


def _ruta_del_enlace(html: str, ruta: str) -> str:
    return f"/publico/{ruta}/" + html.split(f"/publico/{ruta}/")[1].split('"')[0]


def test_flujo_completo_de_una_supresion(repo, url, monkeypatch):
    monkeypatch.setattr(config, "enlaces_secreto", "secreto")
    monkeypatch.setattr(config, "admin_correo", "admin@ejemplo.co")
    monkeypatch.setattr(config, "admin_hash", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash("clave"))
    monkeypatch.setattr(config, "sesion_secreto", "s" * 40)
    sesion_admin.olvidar_revocadas()
    _ejecutar(url, "DELETE FROM organizaciones")
    app = crear_app(habilitar_consola=False)
    app.dependency_overrides[publico.obtener_repositorio] = lambda: repo
    app.dependency_overrides[publico.obtener_limitador] = lambda: LimitadorPorIP(20, 3600)
    app.dependency_overrides[admin.obtener_repositorio] = lambda: RepositorioAdmin(url)
    app.dependency_overrides[admin.obtener_limitador_login] = lambda: LimitadorPorIP(5, 900)
    cliente = TestClient(app, base_url="https://testserver")
    proveedor = Proveedor()
    _diagnostico(repo)
    _ejecutar(url, "UPDATE trabajos SET estado = 'enviado'")       # los correos del registro no son el objeto de esta prueba

    assert cliente.post("/publico/derechos", json={"correo": CORREO, "tipo": "supresion", "detalle": "Soy Ana Ruiz"}).status_code == 202
    assert outbox.procesar_siguiente(repo, proveedor)
    confirmar = _ruta_del_enlace(proveedor.mensajes[0].html, "derechos/confirmar")
    assert proveedor.mensajes[0].para == CORREO

    assert cliente.post("/admin/login", data={"contrasena": "clave"}, follow_redirects=False).status_code == 303
    assert cliente.get("/admin/derechos").json()["solicitudes"] == []     # sin confirmar no llega al administrador

    assert cliente.get(confirmar).status_code == 200                      # el GET de un filtro de correo no confirma
    assert cliente.get("/admin/derechos").json()["solicitudes"] == []
    assert cliente.post(confirmar).status_code == 200

    pendiente = cliente.get("/admin/derechos").json()["solicitudes"][0]
    assert pendiente["correo"] == CORREO and pendiente["estado"] == "pendiente"
    assert outbox.procesar_siguiente(repo, proveedor)
    assert proveedor.mensajes[1].para == "admin@ejemplo.co"
    assert "Ana Ruiz" in cliente.get("/admin/derechos/ver").text

    assert cliente.post(f"/admin/derechos/{pendiente['id']}/resolver").status_code == 200
    assert cliente.post(f"/admin/derechos/{pendiente['id']}/resolver").status_code == 409
    assert _rastros_en_toda_la_base(url) == {}
    assert cliente.get("/admin/derechos").json()["solicitudes"][0]["correo"] is None
    assert cliente.post(confirmar).status_code == 200                     # un enlace viejo ya no hace nada
    assert len(_trabajos(url, "notificar_derechos")) == 1
