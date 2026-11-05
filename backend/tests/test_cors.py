"""T08b: CORS solo para la landing y solo en /publico/* (plan §11)."""
import pytest
from fastapi.testclient import TestClient

from app.config import Configuracion, config
from app.main import crear_app

LANDING = "https://jherz.tech"
AJENO = "https://sitio-ajeno.example"


def _preflight(cliente: TestClient, ruta: str, origen: str, metodo: str = "POST", cabeceras: str = "content-type,idempotency-key"):
    return cliente.options(ruta, headers={"Origin": origen, "Access-Control-Request-Method": metodo,
                                          "Access-Control-Request-Headers": cabeceras})


@pytest.fixture
def cliente(monkeypatch) -> TestClient:
    monkeypatch.setattr(config, "alix_cors_origenes", LANDING)
    return TestClient(crear_app(habilitar_consola=False))


# --- Origen autorizado ----------------------------------------------------------------------
def test_preflight_permite_post_con_las_cabeceras_del_registro(cliente):
    respuesta = _preflight(cliente, "/publico/diagnosticos", LANDING)
    assert respuesta.status_code == 200
    assert respuesta.headers["access-control-allow-origin"] == LANDING
    assert "POST" in respuesta.headers["access-control-allow-methods"]
    permitidas = respuesta.headers["access-control-allow-headers"].lower()
    assert "content-type" in permitidas and "idempotency-key" in permitidas


def test_get_lleva_la_cabecera_de_origen(cliente):
    respuesta = cliente.get("/publico/encuesta", headers={"Origin": LANDING})
    assert respuesta.status_code == 200
    assert respuesta.headers["access-control-allow-origin"] == LANDING


def test_un_error_de_la_api_tambien_lleva_la_cabecera(cliente):
    """Sin ella, el navegador oculta el 422 y la landing no puede mostrar el error junto al campo."""
    respuesta = cliente.post("/publico/diagnosticos", content=b"{}", headers={"Origin": LANDING})
    assert respuesta.status_code == 422
    assert respuesta.headers["access-control-allow-origin"] == LANDING


def test_la_landing_puede_leer_retry_after(cliente):
    respuesta = cliente.get("/publico/encuesta", headers={"Origin": LANDING})
    assert "retry-after" in respuesta.headers["access-control-expose-headers"].lower()


def test_no_permite_credenciales(cliente):
    respuesta = _preflight(cliente, "/publico/diagnosticos", LANDING)
    assert "access-control-allow-credentials" not in respuesta.headers


# --- Origen no autorizado -------------------------------------------------------------------
@pytest.mark.parametrize("origen", [AJENO, "http://jherz.tech", "https://jherz.tech.ajeno.example", "https://otro.jherz.tech", "null"])
def test_origen_no_autorizado_no_recibe_permiso(cliente, origen):
    assert "access-control-allow-origin" not in _preflight(cliente, "/publico/diagnosticos", origen).headers
    assert "access-control-allow-origin" not in cliente.get("/publico/encuesta", headers={"Origin": origen}).headers


@pytest.mark.parametrize("metodo", ["PUT", "DELETE", "PATCH"])
def test_preflight_rechaza_otros_metodos(cliente, metodo):
    assert _preflight(cliente, "/publico/diagnosticos", LANDING, metodo=metodo).status_code == 400


def test_preflight_rechaza_otras_cabeceras(cliente):
    assert _preflight(cliente, "/publico/diagnosticos", LANDING, cabeceras="x-otra").status_code == 400


# --- Administración -------------------------------------------------------------------------
@pytest.mark.parametrize("origen", [LANDING, AJENO])
@pytest.mark.parametrize("ruta", ["/admin", "/admin/login", "/admin/diagnosticos"])
def test_admin_no_responde_a_ningun_origen(cliente, origen, ruta):
    assert "access-control-allow-origin" not in _preflight(cliente, ruta, origen).headers
    assert "access-control-allow-origin" not in cliente.get(ruta, headers={"Origin": origen}).headers


def test_una_ruta_que_solo_empieza_parecido_no_tiene_cors(cliente):
    respuesta = cliente.get("/publicoadmin", headers={"Origin": LANDING})
    assert "access-control-allow-origin" not in respuesta.headers


# --- Configuración --------------------------------------------------------------------------
def test_por_defecto_solo_la_landing(monkeypatch):
    monkeypatch.delenv("ALIX_CORS_ORIGENES", raising=False)
    assert Configuracion(_env_file=None).cors_origenes == ["https://www.jherz.tech", LANDING]


def test_los_origenes_vienen_de_la_variable(monkeypatch):
    preview = "https://alix-landing-preview.onrender.com"
    monkeypatch.setenv("ALIX_CORS_ORIGENES", f"{LANDING}, {preview},http://localhost:4321")
    assert Configuracion(_env_file=None).cors_origenes == [LANDING, preview, "http://localhost:4321"]


def test_un_origen_de_la_variable_queda_autorizado(monkeypatch):
    monkeypatch.setattr(config, "alix_cors_origenes", f"{LANDING},http://localhost:4321")
    cliente = TestClient(crear_app(habilitar_consola=False))
    respuesta = cliente.get("/publico/encuesta", headers={"Origin": "http://localhost:4321"})
    assert respuesta.headers["access-control-allow-origin"] == "http://localhost:4321"


@pytest.mark.parametrize("valor", ["*", "https://*.jherz.tech", "jherz.tech", "https://jherz.tech/", "https://jherz.tech/ruta",
                                   "ftp://jherz.tech", f"{LANDING},*"])
def test_un_origen_invalido_o_comodin_impide_arrancar(monkeypatch, valor):
    monkeypatch.setenv("ALIX_CORS_ORIGENES", valor)
    with pytest.raises(ValueError):
        Configuracion(_env_file=None)
