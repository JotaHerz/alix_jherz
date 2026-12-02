"""Administración (spec 001, T13): sesión, 401 en todo `/admin`, filtros, detalle, PDF y conversión.
Repositorio en memoria; las pruebas contra Postgres están en test_repositorio_publico.py (-m db)."""
import uuid
from datetime import datetime, timezone

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app.api import admin
from app.db.repositorio import texto_a_valor, valor_a_texto
from app.db.repositorio_admin import (DiagnosticoInexistente, SinNombre, SolicitudInexistente,
                                      SolicitudYaResuelta, YaConvertido)
from app.diagnostico.motor import diagnosticar
from app.main import crear_app
from app.seguridad.limite import LimitePorIP
from app.seguridad.sesion_admin import COOKIE, SesionesAdmin, credenciales_validas

RESPUESTAS = {"ctx_sector": "Comercio y distribución", "ctx_tamano": "51-200", "ctx_rol": "Gerencia o dirección",
              "ctx_objetivo": "Reducir costos operativos", "ctx_dolores": ["Pedidos y ventas"],
              "ctx_dolor": "Los pedidos llegan por WhatsApp", "ctx_plazo": "0–3 meses",
              "est_1": 2, "est_2": 2, "pro_1": 2, "pro_2": 1, "dat_1": 2, "dat_2": 1, "tec_1": 1, "tec_2": 3,
              "tal_1": 3, "tal_2": 1, "cul_1": 3, "cul_2": 2, "cli_1": 3, "cli_2": 1, "ia_1": 1, "ia_2": 1, "ia_3": 2}
ID = str(uuid.uuid4())
SID = str(uuid.uuid4())


class Reloj:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

AHORA = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)


class RepoAdminFalso:
    def __init__(self):
        self.filtros, self.conversiones = [], []
        self.resoluciones = []
        self.solicitud = {"id": uuid.UUID(SID), "correo": "ana@ejemplo.co", "tipo": "supresion",
                          "detalle": "<b>borren</b>", "estado": "pendiente", "creado": AHORA, "resuelto": None,
                          "resuelto_por": None}
        self.organizacion_id = None
        self.fila = {"id": uuid.UUID(ID), "creado": AHORA, "sector": "Comercio y distribución", "indice": 31,
                     "nivel": 2, "lead_score": 77, "estado_informe": "entregado", "estado_agenda": "agendada",
                     "organizacion_id": None, "nombre": "Ana Prueba", "organizacion": "Distribuidora X",
                     "cargo": "Gerente", "ciudad": "Barranquilla", "suprimido": None}

    def listar_diagnosticos(self, **filtros):
        self.filtros.append(filtros)
        return {"total": 1, "pagina": filtros["pagina"], "por_pagina": filtros["por_pagina"],
                "diagnosticos": [self.fila]}

    def datos_diagnostico(self, diagnostico_id):
        if diagnostico_id != ID:
            return None
        resultado = diagnosticar(RESPUESTAS)
        return {**self.fila, "prospecto_id": uuid.uuid4(), "correo": "ana@ejemplo.co", "telefono": None,
                "respuestas": RESPUESTAS, "resultado": resultado, "versiones": resultado["versiones"],
                "convertido_por": None, "organizacion_id": self.organizacion_id}

    def autorizaciones(self, prospecto_id):
        return [{"finalidad": "informe_y_contacto", "aceptada": True, "version_politica": "2026-12-01", "fecha": AHORA}]

    def citas(self, diagnostico_id):
        return [{"inicio": AHORA, "estado": "agendada"}]

    def solicitudes_titular(self, estado=None):
        return [self.solicitud] if estado in (None, self.solicitud["estado"]) else []

    def resolver_solicitud(self, solicitud_id, decision, resuelto_por, conservar, preguntas_texto):
        if solicitud_id != SID:
            raise SolicitudInexistente(solicitud_id)
        if self.solicitud["estado"] != "pendiente":
            raise SolicitudYaResuelta(self.solicitud["estado"])
        self.resoluciones.append((solicitud_id, decision, resuelto_por, conservar, preguntas_texto))
        self.solicitud.update(estado=decision, resuelto=AHORA, resuelto_por=resuelto_por)
        return {"id": solicitud_id, "tipo": "supresion", "estado": decision, "diagnosticos_anonimizados": 1}

    def convertir(self, diagnostico_id, convertido_por, nombre=None):
        if diagnostico_id != ID:
            raise DiagnosticoInexistente(diagnostico_id)
        if self.organizacion_id:
            raise YaConvertido(self.organizacion_id)
        if nombre == "":
            raise SinNombre(diagnostico_id)
        self.conversiones.append((diagnostico_id, convertido_por, nombre))
        self.organizacion_id = str(uuid.uuid4())
        return self.organizacion_id


@pytest.fixture
def entorno():
    app = crear_app(habilitar_consola=False)
    repo, reloj = RepoAdminFalso(), Reloj()
    estado = {"repo": repo, "reloj": reloj, "sesiones": SesionesAdmin(horas=8, reloj=reloj),
              "limite": LimitePorIP(5, 900, reloj=reloj), "pdf": lambda datos: b"%PDF-1.7 falso"}
    app.dependency_overrides[admin.obtener_repo] = lambda: repo
    app.dependency_overrides[admin.obtener_sesiones] = lambda: estado["sesiones"]
    app.dependency_overrides[admin.obtener_limite_login] = lambda: estado["limite"]
    app.dependency_overrides[admin.obtener_verificador] = lambda: lambda u, c: (u, c) == ("jacob", "clave-correcta")
    app.dependency_overrides[admin.obtener_generador_pdf] = lambda: estado["pdf"]
    estado["cliente"] = TestClient(app, base_url="https://testserver", follow_redirects=False)
    return estado


def _entrar(cliente, usuario="jacob", contrasena="clave-correcta"):
    return cliente.post("/admin/login", data={"usuario": usuario, "contrasena": contrasena})


@pytest.fixture
def sesion(entorno):
    assert _entrar(entorno["cliente"]).status_code == 303
    return entorno


# --- Sin sesión ⇒ 401 en todo /admin (REQ-7.4) -----------------------------------------------
RUTAS_PROTEGIDAS = [
    ("GET", "/admin/"), ("GET", "/admin/diagnosticos"), ("GET", f"/admin/diagnosticos/{ID}"),
    ("GET", f"/admin/diagnosticos/{ID}/informe.pdf"), ("POST", f"/admin/diagnosticos/{ID}/convertir"),
    ("POST", "/admin/logout"), ("GET", f"/admin/panel/{ID}"), ("POST", f"/admin/panel/{ID}/convertir"),
    ("GET", "/admin/derechos"), ("POST", f"/admin/derechos/{SID}/resolver"), ("GET", "/admin/panel-derechos"),
    ("POST", f"/admin/panel-derechos/{SID}/resolver"),
]


@pytest.mark.parametrize("metodo, ruta", RUTAS_PROTEGIDAS)
def test_sin_sesion_todo_admin_responde_401(entorno, metodo, ruta):
    r = entorno["cliente"].request(metodo, ruta)
    assert r.status_code == 401
    assert "Ana" not in r.text and "Distribuidora" not in r.text
    assert entorno["repo"].filtros == [] and entorno["repo"].conversiones == [] and entorno["repo"].resoluciones == []


@pytest.mark.parametrize("metodo, ruta", RUTAS_PROTEGIDAS)
def test_cookie_inventada_responde_401(entorno, metodo, ruta):
    entorno["cliente"].cookies.set(COOKIE, "token-inventado")
    assert entorno["cliente"].request(metodo, ruta).status_code == 401


def test_no_queda_ninguna_ruta_admin_sin_probar():
    rutas = {(m, r.path) for r in admin.router.routes for m in r.methods}
    publicas = {("GET", "/admin/login"), ("POST", "/admin/login")}
    probadas = {(m, r.replace(ID, "{diagnostico_id}").replace(SID, "{solicitud_id}")) for m, r in RUTAS_PROTEGIDAS}
    assert rutas - publicas == probadas


# --- Entrada, cookie y límite -----------------------------------------------------------------
def test_formulario_de_entrada_sin_sesion(entorno):
    r = entorno["cliente"].get("/admin/login")
    assert r.status_code == 200 and 'name="contrasena"' in r.text


def test_entrar_pone_cookie_segura(entorno):
    r = _entrar(entorno["cliente"])
    assert r.status_code == 303 and r.headers["location"] == "/admin/"
    cookie = r.headers["set-cookie"].lower()
    assert cookie.startswith(COOKIE.lower() + "=")
    assert all(x in cookie for x in ("httponly", "secure", "samesite=strict", "path=/"))
    assert "domain" not in cookie


def test_contrasena_incorrecta_401_sin_cookie(entorno):
    r = _entrar(entorno["cliente"], contrasena="otra")
    assert r.status_code == 401 and "set-cookie" not in r.headers
    assert "incorrectos" in r.text


def test_cinco_intentos_por_ventana_y_luego_429(entorno):
    for _ in range(5):
        assert _entrar(entorno["cliente"], contrasena="mala").status_code == 401
    r = _entrar(entorno["cliente"])                # aun con la clave correcta
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    entorno["reloj"].t += 901
    assert _entrar(entorno["cliente"]).status_code == 303


def test_salir_invalida_la_sesion(sesion):
    cliente = sesion["cliente"]
    token = cliente.cookies.get(COOKIE)
    assert cliente.post("/admin/logout").status_code == 303
    cliente.cookies.set(COOKIE, token)            # reusar el token viejo no sirve
    assert cliente.get("/admin/diagnosticos").status_code == 401


def test_la_sesion_vence(sesion):
    sesion["reloj"].t += 8 * 3600 + 1
    assert sesion["cliente"].get("/admin/diagnosticos").status_code == 401


def test_cabeceras_sin_cache(sesion):
    r = sesion["cliente"].get("/admin/diagnosticos")
    assert r.headers["cache-control"] == "no-store" and r.headers["x-frame-options"] == "DENY"


# --- Listado y filtros (REQ-7.3) ---------------------------------------------------------------
def test_lista_con_filtros(sesion):
    r = sesion["cliente"].get("/admin/diagnosticos", params={"sector": "Salud", "nivel": 2, "score_min": 60,
                                                             "estado": "sesion_agendada", "pagina": 2,
                                                             "por_pagina": 10})
    assert r.status_code == 200
    assert sesion["repo"].filtros[-1] == {"sector": "Salud", "nivel": 2, "score_min": 60,
                                          "estado": "sesion_agendada", "pagina": 2, "por_pagina": 10}
    fila = r.json()["diagnosticos"][0]
    assert fila["id"] == ID and fila["lead_score"] == 77 and fila["organizacion"] == "Distribuidora X"


def test_lista_sin_filtros_usa_valores_por_defecto(sesion):
    sesion["cliente"].get("/admin/diagnosticos")
    assert sesion["repo"].filtros[-1] == {"sector": None, "nivel": None, "score_min": None, "estado": None,
                                          "pagina": 1, "por_pagina": 25}


@pytest.mark.parametrize("params", [{"nivel": 6}, {"nivel": 0}, {"score_min": 101}, {"estado": "otro"},
                                    {"por_pagina": 500}, {"pagina": 0}])
def test_filtros_invalidos_422(sesion, params):
    assert sesion["cliente"].get("/admin/diagnosticos", params=params).status_code == 422
    assert sesion["repo"].filtros == []


def test_panel_html_lista_y_escapa(sesion):
    sesion["repo"].fila["organizacion"] = "<script>alert(1)</script>"
    r = sesion["cliente"].get("/admin/", params={"nivel": "2", "estado": "", "sector": ""})
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "<script>alert(1)</script>" not in r.text and "&lt;script&gt;" in r.text
    assert sesion["repo"].filtros[-1]["nivel"] == 2 and sesion["repo"].filtros[-1]["estado"] is None


# --- Detalle y PDF ----------------------------------------------------------------------------
def test_detalle_con_cita_autorizaciones_y_plan(sesion):
    d = sesion["cliente"].get(f"/admin/diagnosticos/{ID}").json()
    assert d["prospecto"]["correo"] == "ana@ejemplo.co" and d["lead_score"] == 77
    assert d["citas"] == [{"inicio": AHORA.isoformat(), "estado": "agendada"}]
    assert d["autorizaciones"][0]["finalidad"] == "informe_y_contacto"
    assert d["plan_recomendado"]["clave"] in ("esencial", "profesional", "empresarial")
    assert "clave_idempotencia" not in d


@pytest.mark.parametrize("diagnostico_id", [str(uuid.uuid4()), "no-es-uuid"])
def test_detalle_inexistente_404(sesion, diagnostico_id):
    assert sesion["cliente"].get(f"/admin/diagnosticos/{diagnostico_id}").status_code == 404


def test_panel_detalle_html(sesion):
    r = sesion["cliente"].get(f"/admin/panel/{ID}")
    assert r.status_code == 200 and "Convertir en organización de ALIX" in r.text


def test_informe_pdf_regenerado(sesion):
    r = sesion["cliente"].get(f"/admin/diagnosticos/{ID}/informe.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and f"informe-{ID}.pdf" in r.headers["content-disposition"]


def test_informe_pdf_sin_weasyprint_503(sesion):
    def sin_weasyprint(datos):
        raise ImportError("weasyprint")
    sesion["pdf"] = sin_weasyprint
    assert sesion["cliente"].get(f"/admin/diagnosticos/{ID}/informe.pdf").status_code == 503


# --- Conversión (REQ-10.1, 10.2) ----------------------------------------------------------------
def test_convertir_registra_quien(sesion):
    r = sesion["cliente"].post(f"/admin/diagnosticos/{ID}/convertir")
    assert r.status_code == 201
    assert r.json()["convertido_por"] == "jacob"
    assert r.json()["recomendacion_plan"] == f"/organizaciones/{r.json()['organizacion_id']}/recomendacion-plan"
    assert sesion["repo"].conversiones == [(ID, "jacob", None)]


def test_convertir_con_nombre(sesion):
    sesion["cliente"].post(f"/admin/diagnosticos/{ID}/convertir", json={"nombre": "Distribuidora X S.A.S."})
    assert sesion["repo"].conversiones[-1][2] == "Distribuidora X S.A.S."


def test_convertir_dos_veces_409(sesion):
    primera = sesion["cliente"].post(f"/admin/diagnosticos/{ID}/convertir").json()
    r = sesion["cliente"].post(f"/admin/diagnosticos/{ID}/convertir")
    assert r.status_code == 409 and r.json()["detail"]["organizacion_id"] == primera["organizacion_id"]


def test_convertir_inexistente_404(sesion):
    assert sesion["cliente"].post(f"/admin/diagnosticos/{uuid.uuid4()}/convertir").status_code == 404


def test_convertir_sin_nombre_422(sesion):
    assert sesion["cliente"].post(f"/admin/diagnosticos/{ID}/convertir", json={"nombre": ""}).status_code == 422


def test_convertir_desde_el_panel_redirige(sesion):
    r = sesion["cliente"].post(f"/admin/panel/{ID}/convertir", data={"nombre": "Distribuidora X"})
    assert r.status_code == 303 and r.headers["location"] == f"/admin/panel/{ID}"
    assert sesion["repo"].conversiones == [(ID, "jacob", "Distribuidora X")]


# --- Contraseña argon2 -------------------------------------------------------------------------
@pytest.fixture(scope="module")
def hash_clave():
    return PasswordHasher().hash("una-clave-larga-de-prueba")


def test_credenciales_argon2(hash_clave):
    assert credenciales_validas("jacob", "una-clave-larga-de-prueba", "jacob", hash_clave)
    assert not credenciales_validas("jacob", "otra", "jacob", hash_clave)
    assert not credenciales_validas("otro", "una-clave-larga-de-prueba", "jacob", hash_clave)


def test_sin_hash_nadie_entra():
    assert not credenciales_validas("jacob", "", "jacob", "")
    assert not credenciales_validas("jacob", "cualquiera", "jacob", "")


def test_hash_corrupto_no_entra():
    assert not credenciales_validas("jacob", "x", "jacob", "no-es-un-hash")


# --- Respuestas de selección múltiple en respuestas_encuesta -------------------------------------
def test_listas_ida_y_vuelta_como_json():
    texto = valor_a_texto(["Pedidos y ventas", "Inventario y compras"])
    assert texto == '["Pedidos y ventas", "Inventario y compras"]'
    assert texto_a_valor("ctx_dolores", texto) == ["Pedidos y ventas", "Inventario y compras"]
    assert texto_a_valor("ctx_dolores", valor_a_texto([])) == []


def test_texto_libre_no_se_decodifica():
    assert texto_a_valor("ctx_dolor", '["no es lista"]') == '["no es lista"]'
    assert texto_a_valor("est_1", valor_a_texto(3)) == "3"


# --- Derechos del titular (T14, REQ-8.2) ---------------------------------------------------------
def test_lista_solicitudes_de_derechos(sesion):
    r = sesion["cliente"].get("/admin/derechos", params={"estado": "pendiente"}).json()
    assert r["solicitudes"][0]["correo"] == "ana@ejemplo.co" and r["solicitudes"][0]["tipo"] == "supresion"
    assert sesion["cliente"].get("/admin/derechos", params={"estado": "resuelta"}).json()["solicitudes"] == []
    assert sesion["cliente"].get("/admin/derechos", params={"estado": "otro"}).status_code == 422


def test_aprobar_supresion_usa_la_politica_y_borra_texto_libre(sesion):
    r = sesion["cliente"].post(f"/admin/derechos/{SID}/resolver", json={"decision": "resuelta"})
    assert r.status_code == 200 and r.json()["diagnosticos_anonimizados"] == 1
    _, decision, por, conservar, textos = sesion["repo"].resoluciones[0]
    assert (decision, por, conservar) == ("resuelta", "jacob", True)
    assert textos == ["ctx_dolor"]                    # las preguntas `texto` de la encuesta


def test_resolver_dos_veces_409(sesion):
    sesion["cliente"].post(f"/admin/derechos/{SID}/resolver", json={"decision": "rechazada"})
    r = sesion["cliente"].post(f"/admin/derechos/{SID}/resolver", json={"decision": "resuelta"})
    assert r.status_code == 409 and len(sesion["repo"].resoluciones) == 1


@pytest.mark.parametrize("solicitud_id", [str(uuid.uuid4()), "no-es-uuid"])
def test_resolver_inexistente_404(sesion, solicitud_id):
    r = sesion["cliente"].post(f"/admin/derechos/{solicitud_id}/resolver", json={"decision": "resuelta"})
    assert r.status_code == 404


@pytest.mark.parametrize("cuerpo", [{"decision": "aprobada"}, {"decision": "resuelta", "extra": 1}, {}])
def test_decision_invalida_422(sesion, cuerpo):
    assert sesion["cliente"].post(f"/admin/derechos/{SID}/resolver", json=cuerpo).status_code == 422


def test_panel_derechos_escapa_y_resuelve(sesion):
    r = sesion["cliente"].get("/admin/panel-derechos")
    assert r.status_code == 200 and "&lt;b&gt;borren" in r.text and "Aprobar supresión" in r.text
    r = sesion["cliente"].post(f"/admin/panel-derechos/{SID}/resolver", data={"decision": "resuelta"})
    assert r.status_code == 303 and r.headers["location"] == "/admin/panel-derechos"
    assert sesion["repo"].resoluciones[0][1] == "resuelta"
    assert sesion["cliente"].post(f"/admin/panel-derechos/{SID}/resolver", data={"decision": "x"}).status_code == 422
