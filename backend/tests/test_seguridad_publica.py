"""T08: posición de la IP tras el proxy, límite en memoria y verificación de Turnstile (spec C29, REQ-3.7)."""
import httpx
import pytest

from app import metodologia
from app.config import Configuracion
from app.seguridad.limite import LimitadorPorIP, ip_cliente
from app.seguridad.turnstile import TurnstileNoDisponible, verificar


# --- IP del cliente -------------------------------------------------------------------------
@pytest.mark.parametrize("cabeceras, saltos, esperada", [
    (["203.0.113.7"], 1, "203.0.113.7"),
    (["1.1.1.1, 203.0.113.7"], 1, "203.0.113.7"),                  # lo de la izquierda lo pudo escribir el cliente
    (["1.1.1.1", "203.0.113.7"], 1, "203.0.113.7"),                # cabeceras duplicadas: manda la última
    (["1.1.1.1, 203.0.113.7, 10.0.0.1"], 2, "203.0.113.7"),
    (["  203.0.113.7  "], 1, "203.0.113.7"),
    (["2001:DB8:0:0::1"], 1, "2001:db8::/64"),                     # forma canónica, por red /64: no se evade cambiando la escritura ni la dirección
])
def test_toma_la_posicion_configurada_contando_desde_la_derecha(cabeceras, saltos, esperada):
    assert ip_cliente(cabeceras, saltos, "10.9.9.9") == esperada


@pytest.mark.parametrize("cabeceras, saltos", [
    ([], 1),                     # sin cabecera
    (["no-es-ip"], 1),           # basura en la posición de confianza
    ([""], 1),
    (["203.0.113.7"], 2),        # menos valores que saltos: no se confía en lo que hay
])
def test_sin_valor_confiable_usa_la_ip_de_la_conexion(cabeceras, saltos):
    assert ip_cliente(cabeceras, saltos, "10.9.9.9") == "10.9.9.9"


def test_sin_conexion_conocida_comparte_un_contador():
    assert ip_cliente([], 1, None) == "desconocida"


@pytest.mark.parametrize("valor", ["0", "-1", "dos"])
def test_saltos_invalidos_impiden_arrancar(monkeypatch, valor):
    monkeypatch.setenv("ALIX_IP_SALTOS_PROXY", valor)
    with pytest.raises(ValueError):
        Configuracion(_env_file=None)


def test_por_defecto_es_el_ultimo_valor(monkeypatch):
    monkeypatch.delenv("ALIX_IP_SALTOS_PROXY", raising=False)
    assert Configuracion(_env_file=None).alix_ip_saltos_proxy == 1


# --- Límite en memoria ----------------------------------------------------------------------
class Reloj:
    def __init__(self):
        self.ahora = 1000.0

    def __call__(self) -> float:
        return self.ahora


def test_permite_hasta_el_maximo_por_ip():
    limitador = LimitadorPorIP(2, 60, reloj=Reloj())
    assert [limitador.permitir("a") for _ in range(3)] == [True, True, False]
    assert limitador.permitir("b") is True


def test_la_ventana_se_desliza():
    reloj = Reloj()
    limitador = LimitadorPorIP(1, 60, reloj=reloj)
    assert limitador.permitir("a") is True
    reloj.ahora += 59
    assert limitador.permitir("a") is False
    reloj.ahora += 2
    assert limitador.permitir("a") is True


def test_los_rechazos_no_alargan_el_bloqueo():
    reloj = Reloj()
    limitador = LimitadorPorIP(1, 60, reloj=reloj)
    limitador.permitir("a")
    for _ in range(5):
        reloj.ahora += 10
        limitador.permitir("a")
    reloj.ahora += 11
    assert limitador.permitir("a") is True


def test_olvida_las_ip_vencidas_para_no_crecer_sin_limite():
    reloj = Reloj()
    limitador = LimitadorPorIP(1, 60, reloj=reloj)
    for numero in range(100):
        limitador.permitir(f"ip-{numero}")
    reloj.ahora += 61
    limitador.permitir("nueva")
    assert limitador.ips_en_memoria() == 1


# --- Turnstile ------------------------------------------------------------------------------
def _cliente(respuesta: httpx.Response | Exception, peticiones: list | None = None) -> httpx.Client:
    def manejar(peticion: httpx.Request) -> httpx.Response:
        if peticiones is not None:
            peticiones.append(peticion)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta
    return httpx.Client(transport=httpx.MockTransport(manejar))


def test_token_valido_verifica_y_no_envia_la_ip():
    peticiones: list[httpx.Request] = []
    cliente = _cliente(httpx.Response(200, json={"success": True, "error-codes": []}), peticiones)
    assert verificar("tok", secreto="sec", cliente=cliente) is True
    assert str(peticiones[0].url) == "https://challenges.cloudflare.com/turnstile/v0/siteverify"
    cuerpo = peticiones[0].content.decode()
    assert "secret=sec" in cuerpo and "response=tok" in cuerpo and "remoteip" not in cuerpo


@pytest.mark.parametrize("codigo", ["invalid-input-response", "timeout-or-duplicate", "missing-input-response"])
def test_un_token_malo_o_repetido_no_verifica(codigo):
    cliente = _cliente(httpx.Response(200, json={"success": False, "error-codes": [codigo]}))
    assert verificar("tok", secreto="sec", cliente=cliente) is False


@pytest.mark.parametrize("codigo", ["invalid-input-secret", "missing-input-secret", "bad-request", "internal-error"])
def test_un_fallo_nuestro_o_de_cloudflare_no_culpa_al_visitante(codigo):
    cliente = _cliente(httpx.Response(200, json={"success": False, "error-codes": [codigo]}))
    with pytest.raises(TurnstileNoDisponible):
        verificar("tok", secreto="sec", cliente=cliente)


@pytest.mark.parametrize("respuesta", [
    httpx.ConnectError("sin red"), httpx.ReadTimeout("lento"),
    httpx.Response(500, text="<html>error</html>"), httpx.Response(200, json=["no es objeto"]),
])
def test_sin_respuesta_util_no_deja_pasar(respuesta):
    with pytest.raises(TurnstileNoDisponible):
        verificar("tok", secreto="sec", cliente=_cliente(respuesta))


def test_success_debe_ser_verdadero_de_forma_explicita():
    cliente = _cliente(httpx.Response(200, json={"success": "true", "error-codes": []}))
    assert verificar("tok", secreto="sec", cliente=cliente) is False


def test_sin_secreto_no_deja_pasar(monkeypatch):
    monkeypatch.setattr("app.seguridad.turnstile.config.turnstile_secret", "")
    with pytest.raises(TurnstileNoDisponible):
        verificar("tok")


def test_el_secreto_se_lee_de_la_variable_que_define_el_plan(monkeypatch):
    monkeypatch.setenv("TURNSTILE_SECRET", "desde-el-entorno")
    assert Configuracion(_env_file=None).turnstile_secret == "desde-el-entorno"


# --- Política de autorización ---------------------------------------------------------------
def test_la_version_vigente_existe_y_trae_las_dos_finalidades():
    politica = metodologia.politica_autorizacion()
    finalidades = politica["versiones"][politica["vigente"]]["finalidades"]
    assert finalidades["informe"]["obligatoria"] is True
    assert finalidades["contenido"]["obligatoria"] is False
    assert all(f["texto"].strip() for f in finalidades.values())


def test_las_versiones_son_texto_para_coincidir_con_lo_que_envia_el_cliente():
    politica = metodologia.politica_autorizacion()
    assert isinstance(politica["vigente"], str)
    assert all(isinstance(v, str) for v in politica["versiones"])
