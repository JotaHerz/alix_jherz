"""API pública del diagnóstico (spec 001, T08): GET /publico/encuesta y POST /publico/diagnosticos.
Repositorio en memoria, Turnstile simulado y límite con reloj falso (plan §10)."""
import copy
import io
import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app import metodologia
from app.api import publico
from app.main import crear_app
from app.seguridad import turnstile
from app.seguridad.limite import LimitePorIP

# Igual a evals/casos/empresa_ficticia_01.yaml ("Excel" en ctx_dolor hace relevante la ruta datos)
RESPUESTAS = {"ctx_sector": "Comercio y distribución", "ctx_tamano": "51-200", "ctx_rol": "Gerencia o dirección",
              "ctx_objetivo": "Reducir costos operativos", "ctx_dolores": ["Pedidos y ventas"],
              "ctx_dolor": "Los pedidos llegan por WhatsApp y se digitan a mano en Excel", "ctx_plazo": "0–3 meses",
              "est_1": 2, "est_2": 2, "pro_1": 2, "pro_2": 1, "dat_1": 2, "dat_2": 1, "tec_1": 1, "tec_2": 3,
              "tal_1": 3, "tal_2": 1, "cul_1": 3, "cul_2": 2, "cli_1": 3, "cli_2": 1, "ia_1": 1, "ia_2": 1, "ia_3": 2}
VERSION = metodologia.consentimiento()["vigente"]


def _cuerpo(**cambios) -> dict:
    cuerpo = {"respuestas": copy.deepcopy(RESPUESTAS),
              "registro": {"nombre": "Ana Prueba", "correo": "ana@ejemplo.co", "organizacion": "Distribuidora X",
                           "cargo": "Gerente", "ciudad": "Barranquilla", "telefono": ""},
              "consentimiento": {"acepta_tratamiento": True, "acepta_contenido": False, "version_politica": VERSION},
              "turnstile_token": "ok", "campo_trampa": ""}
    for ruta, valor in cambios.items():           # "registro__correo" = cuerpo["registro"]["correo"]
        *padres, hoja = ruta.split("__")
        destino = cuerpo
        for p in padres:
            destino = destino[p]
        destino[hoja] = valor
    return cuerpo


class RepoEnMemoria:
    def __init__(self):
        self.diagnosticos, self.trabajos, self.llamadas, self.eventos = {}, [], [], []
        self.solicitudes = []

    def registrar_evento(self, tipo, sesion, seccion):
        self.eventos.append((tipo, sesion, seccion))

    def registrar_solicitud_titular(self, correo, tipo, detalle):
        self.solicitudes.append((correo, tipo, detalle))
        return str(uuid.uuid4())

    def por_clave(self, clave):
        return next((d for d in self.diagnosticos.values() if d["clave"] == clave), None)

    def registrar_diagnostico(self, clave, respuestas, resultado, lead_score, registro, autorizaciones):
        self.llamadas.append({"registro": registro, "autorizaciones": autorizaciones, "lead_score": lead_score})
        if d := self.por_clave(clave):
            return {"id": d["id"], "nuevo": False}
        i = uuid.uuid4()
        self.diagnosticos[i] = {"id": i, "clave": clave, "resultado": resultado, "lead_score": lead_score}
        self.trabajos += [("enviar_informe", i), ("notificar_admin", i)]
        return {"id": i, "nuevo": True}


class Turnstile:
    def __init__(self, acepta=True):
        self.acepta, self.llamadas = acepta, 0

    def __call__(self, token, ip):
        self.llamadas += 1
        return self.acepta and token == "ok"


class Reloj:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def entorno():
    app = crear_app(habilitar_consola=False)
    e = {"repo": RepoEnMemoria(), "turnstile": Turnstile(), "reloj": Reloj()}
    e["limite"] = LimitePorIP(maximo=3, ventana_s=600, reloj=e["reloj"])
    app.dependency_overrides[publico.obtener_repo] = lambda: e["repo"]
    app.dependency_overrides[publico.obtener_verificador] = lambda: e["turnstile"]
    app.dependency_overrides[publico.obtener_limite] = lambda: e["limite"]
    e["limite_derechos"] = LimitePorIP(maximo=3, ventana_s=600, reloj=e["reloj"])
    app.dependency_overrides[publico.obtener_limite_derechos] = lambda: e["limite_derechos"]
    e["cliente"] = TestClient(app)
    e["post"] = lambda cuerpo, clave=None: e["cliente"].post(
        "/publico/diagnosticos", json=cuerpo, headers={"Idempotency-Key": clave or str(uuid.uuid4())})
    return e


# --- GET /publico/encuesta y /publico/consentimiento ------------------------------------
def test_encuesta_publica_sin_campos_internos(entorno):
    r = entorno["cliente"].get("/publico/encuesta")
    assert r.status_code == 200 and "max-age=300" in r.headers["cache-control"]
    texto = r.text
    assert "rutas_por_opcion" not in texto and '"dimension"' not in texto
    preguntas = [p for s in r.json()["secciones"] for p in s["preguntas"]]
    assert len(preguntas) == 24 and r.json()["version"] == 3
    dolores = next(p for p in preguntas if p["id"] == "ctx_dolores")
    assert dolores["tipo"] == "multiple" and dolores["max"] == 3


def test_consentimiento_publico(entorno):
    c = entorno["cliente"].get("/publico/consentimiento").json()
    assert c["version_politica"] == VERSION
    assert c["finalidades"]["informe_y_contacto"]["obligatoria"] is True
    assert c["finalidades"]["contenido_futuro"]["obligatoria"] is False


# --- 201 ----------------------------------------------------------------------------------
def test_registro_201_con_resultado_publico(entorno):
    inicio = time.perf_counter()
    r = entorno["post"](_cuerpo())
    duracion = time.perf_counter() - inicio
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert (cuerpo["indice"], cuerpo["nivel"], cuerpo["nombre_nivel"]) == (21, 1, "Inicial")
    assert len(cuerpo["dimensiones"]) == 8
    assert cuerpo["rutas_criticas"] == [{"nombre": "Procesos y automatización", "nivel": "critica"},
                                        {"nombre": "Datos y analítica", "nivel": "critica"},
                                        {"nombre": "Tecnología e infraestructura", "nivel": "critica"}]
    assert duracion < 3.0                                      # NFR: resultado < 3 s


def test_resultado_publico_no_expone_lead_score_ni_casos(entorno):
    texto = entorno["post"](_cuerpo()).text
    for interno in ("lead_score", "casos_uso", "recomendacion_plan", "versiones", "ana@ejemplo.co"):
        assert interno not in texto


def test_guarda_evidencia_con_texto_del_servidor_y_lead_score(entorno):
    entorno["post"](_cuerpo(consentimiento__acepta_contenido=True))
    llamada = entorno["repo"].llamadas[0]
    textos = metodologia.consentimiento()["versiones"][VERSION]["finalidades"]
    assert {(a["finalidad"], a["aceptada"]) for a in llamada["autorizaciones"]} == {
        ("informe_y_contacto", True), ("contenido_futuro", True)}
    assert all(a["texto_mostrado"] == textos[a["finalidad"]]["texto"] for a in llamada["autorizaciones"])
    assert llamada["lead_score"] == 92                         # 51-200, Gerencia, 0–3 meses, nivel 1: 30+25+25+20×0.6
    assert llamada["registro"]["telefono"] is None


# --- Idempotencia --------------------------------------------------------------------------
def test_idempotencia_dos_post_un_diagnostico_y_mismo_resultado(entorno):
    clave = str(uuid.uuid4())
    primero = entorno["post"](_cuerpo(), clave)
    segundo = entorno["post"](_cuerpo(turnstile_token="usado"), clave)    # token de un solo uso
    assert (primero.status_code, segundo.status_code) == (201, 409)
    assert primero.json() == segundo.json()
    assert len(entorno["repo"].diagnosticos) == 1
    assert [t for t, _ in entorno["repo"].trabajos].count("enviar_informe") == 1
    assert entorno["turnstile"].llamadas == 1                  # el reintento no vuelve a verificar


def test_clave_de_idempotencia_invalida(entorno):
    r = entorno["cliente"].post("/publico/diagnosticos", json=_cuerpo(), headers={"Idempotency-Key": "abc"})
    assert r.status_code == 422 and "Idempotency-Key" in r.json()["detail"]["errores"]


# --- 422 -----------------------------------------------------------------------------------
def test_sin_autorizacion_422_con_mensaje(entorno):
    r = entorno["post"](_cuerpo(consentimiento__acepta_tratamiento=False))
    assert r.status_code == 422
    mensaje = r.json()["detail"]["errores"]["consentimiento.acepta_tratamiento"]
    assert "autorización" in mensaje and "informe" in mensaje
    assert not entorno["repo"].diagnosticos and entorno["turnstile"].llamadas == 0


def test_version_de_politica_desconocida(entorno):
    r = entorno["post"](_cuerpo(consentimiento__version_politica="1999-01-01"))
    assert "consentimiento.version_politica" in r.json()["detail"]["errores"]


@pytest.mark.parametrize("correo", ["", "ana", "ana@", "ana@ejemplo", "ana ejemplo@x.co", "a@b.c"])
def test_correo_invalido(entorno, correo):
    r = entorno["post"](_cuerpo(registro__correo=correo))
    assert r.status_code == 422 and "registro.correo" in r.json()["detail"]["errores"]


def test_campos_de_registro_obligatorios_y_largos(entorno):
    r = entorno["post"](_cuerpo(registro__ciudad="  ", registro__nombre="x" * 121, registro__telefono="abc"))
    errores = r.json()["detail"]["errores"]
    assert {"registro.ciudad", "registro.nombre", "registro.telefono"} <= set(errores)


@pytest.mark.parametrize("pregunta, valor", [
    ("est_1", 7), ("ctx_sector", "Minería espacial"),
    ("ctx_dolores", ["Pedidos y ventas", "Facturación y cartera", "Reportes e indicadores", "Inventario y compras"]),
    ("ctx_dolor", "x" * 281),
])
def test_respuesta_invalida_422_con_el_campo(entorno, pregunta, valor):
    r = entorno["post"](_cuerpo(**{f"respuestas__{pregunta}": valor}))
    assert r.status_code == 422 and f"respuestas.{pregunta}" in r.json()["detail"]["errores"]


def test_errores_juntos_y_sin_gastar_token_ni_cupo(entorno):
    for _ in range(5):
        entorno["post"](_cuerpo(registro__correo="mal"))
    assert entorno["turnstile"].llamadas == 0
    assert entorno["post"](_cuerpo()).status_code == 201       # el cupo (3) sigue intacto


# --- Anti-bots -----------------------------------------------------------------------------
def test_campo_trampa_rechaza_sin_guardar(entorno):
    r = entorno["post"](_cuerpo(campo_trampa="http://spam"))
    assert r.status_code == 400 and not entorno["repo"].llamadas


def test_turnstile_invalido_403(entorno):
    r = entorno["post"](_cuerpo(turnstile_token="falso"))
    assert r.status_code == 403 and not entorno["repo"].llamadas


def test_limite_por_ip_429_y_se_libera(entorno):
    codigos = [entorno["post"](_cuerpo()).status_code for _ in range(4)]
    assert codigos == [201, 201, 201, 429]
    r = entorno["post"](_cuerpo())
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    entorno["reloj"].t += 601
    assert entorno["post"](_cuerpo()).status_code == 201


# --- Turnstile real (sin red) ------------------------------------------------------------------
def test_turnstile_falla_cerrada_sin_secreto():
    assert turnstile.VerificadorTurnstile(secreto="")("token", "1.2.3.4") is False


def test_turnstile_falla_cerrada_si_cloudflare_no_responde(monkeypatch):
    def sin_red(*a, **k):
        raise OSError("sin red")
    monkeypatch.setattr(turnstile.urllib.request, "urlopen", sin_red)
    assert turnstile.VerificadorTurnstile(secreto="s")("token", None) is False


@pytest.mark.parametrize("respuesta, esperado", [({"success": True}, True), ({"success": False}, False)])
def test_turnstile_lee_la_respuesta(monkeypatch, respuesta, esperado):
    class Respuesta(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(turnstile.urllib.request, "urlopen",
                        lambda *a, **k: Respuesta(json.dumps(respuesta).encode()))
    assert turnstile.VerificadorTurnstile(secreto="s")("token", "1.2.3.4") is esperado


# --- POST /publico/eventos (T12) -------------------------------------------------------------
SESION = str(uuid.uuid4())
SECCION = metodologia.encuesta()["secciones"][1]["titulo"]


@pytest.mark.parametrize("tipo", ["visita", "inicio", "abandono", "registro_completado", "clic_agendar"])
def test_evento_valido_204(entorno, tipo):
    r = entorno["cliente"].post("/publico/eventos", json={"tipo": tipo, "sesion": SESION})
    assert r.status_code == 204 and r.content == b""
    assert entorno["repo"].eventos == [(tipo, SESION, None)]


def test_abandono_guarda_la_seccion(entorno):
    entorno["cliente"].post("/publico/eventos", json={"tipo": "abandono", "sesion": SESION, "seccion": SECCION})
    assert entorno["repo"].eventos == [("abandono", SESION, SECCION)]


@pytest.mark.parametrize("cuerpo", [
    {"tipo": "compra", "sesion": SESION},                                  # fuera de la lista blanca
    {"tipo": "visita", "sesion": "abc"},                                   # sesión no aleatoria
    {"tipo": "visita"},
    {"tipo": "abandono", "sesion": SESION, "seccion": "ana@ejemplo.co"},   # texto libre en la sección
    {"tipo": "visita", "sesion": SESION, "correo": "ana@ejemplo.co"},      # campos extra
    {"tipo": "visita", "sesion": SESION, "nombre": "Ana Prueba"},
])
def test_evento_invalido_422_y_no_se_guarda(entorno, cuerpo):
    r = entorno["cliente"].post("/publico/eventos", json=cuerpo)
    assert r.status_code == 422
    assert entorno["repo"].eventos == []


def test_evento_no_guarda_ip_ni_cabeceras(entorno, caplog):
    caplog.set_level("DEBUG")
    entorno["cliente"].post("/publico/eventos", json={"tipo": "visita", "sesion": SESION},
                            headers={"X-Forwarded-For": "203.0.113.7", "User-Agent": "Navegador/1.0"})
    guardado = repr(entorno["repo"].eventos)
    for dato in ("203.0.113.7", "testclient", "Navegador"):
        assert dato not in guardado and dato not in caplog.text


# --- POST /publico/derechos (T14, REQ-8.1) ---------------------------------------------------
def _derechos(**cambios) -> dict:
    return {"correo": "ana@ejemplo.co", "tipo": "supresion", "detalle": "Quiero que borren mis datos",
            "turnstile_token": "ok", "campo_trampa": "", **cambios}


def test_solicitud_de_derechos_202(entorno):
    r = entorno["cliente"].post("/publico/derechos", json=_derechos(correo="  ana@ejemplo.co "))
    assert r.status_code == 202 and "Ley 1581" in r.json()["mensaje"]
    assert entorno["repo"].solicitudes == [("ana@ejemplo.co", "supresion", "Quiero que borren mis datos")]


def test_la_respuesta_no_revela_si_el_correo_existe(entorno):
    a = entorno["cliente"].post("/publico/derechos", json=_derechos(correo="nadie@ejemplo.co"))
    b = entorno["cliente"].post("/publico/derechos", json=_derechos(tipo="consulta"))
    assert a.status_code == b.status_code == 202 and a.json() == b.json()


@pytest.mark.parametrize("cambios, campo", [({"correo": "no-es-correo"}, "correo"),
                                            ({"detalle": "x" * 1001}, "detalle")])
def test_derechos_invalidos_422(entorno, cambios, campo):
    r = entorno["cliente"].post("/publico/derechos", json=_derechos(**cambios))
    assert r.status_code == 422 and campo in r.json()["detail"]["errores"]
    assert entorno["repo"].solicitudes == [] and entorno["turnstile"].llamadas == 0


@pytest.mark.parametrize("cambios", [{"tipo": "otro"}, {"nombre": "Ana"}])
def test_derechos_tipo_desconocido_o_campos_extra_422(entorno, cambios):
    assert entorno["cliente"].post("/publico/derechos", json=_derechos(**cambios)).status_code == 422
    assert entorno["repo"].solicitudes == []


def test_derechos_campo_trampa_y_turnstile(entorno):
    assert entorno["cliente"].post("/publico/derechos", json=_derechos(campo_trampa="x")).status_code == 400
    assert entorno["cliente"].post("/publico/derechos", json=_derechos(turnstile_token="malo")).status_code == 403
    assert entorno["repo"].solicitudes == []


def test_derechos_limite_por_ip(entorno):
    for _ in range(3):
        assert entorno["cliente"].post("/publico/derechos", json=_derechos()).status_code == 202
    r = entorno["cliente"].post("/publico/derechos", json=_derechos())
    assert r.status_code == 429 and "retry-after" in r.headers


def test_derechos_no_deja_el_correo_en_los_logs(entorno, caplog):
    with caplog.at_level("DEBUG"):
        entorno["cliente"].post("/publico/derechos", json=_derechos())
    assert "ana@ejemplo.co" not in caplog.text and "borren" not in caplog.text
