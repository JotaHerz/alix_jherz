"""T13: sesión, superficie y vista de /admin, con repositorio falso (REQ-7.3, 7.4, 10.1, 10.2; plan §6)."""
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app import metodologia
from app.api import admin
from app.config import config
from app.db.repositorio_admin import DiagnosticoSinDatos, DiagnosticoYaConvertido, Filtros
from app.main import crear_app
from app.seguridad import sesion_admin
from app.seguridad.limite import LimitadorPorIP

CONTRASENA = "una-contraseña-larga"
SECRETO = "s" * 40
HASH = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(CONTRASENA)
ID = "11111111-1111-1111-1111-111111111111"
ORG = "22222222-2222-2222-2222-222222222222"
ESCALA = [p["id"] for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "escala"]
RESPUESTAS = {**{pid: 3 for pid in ESCALA}, "ctx_sector": "salud", "ctx_tamano": "21-250", "ctx_rol": "gerencia",
              "ctx_objetivo": "reducir_costos", "ctx_dolores": ["reportes"], "ctx_plazo": "0_3"}
XSS = "<script>alert('x')</script>"
HTML = {"Accept": "text/html"}


class RepoFalso:
    def __init__(self):
        self.filtros = None
        self.paginacion = None
        self.convertidos: list[tuple[str, str]] = []
        self.error_conversion = None
        self.nombre = "Ana Ruiz"

    def _fila(self) -> dict:
        return {"id": ID, "creado": datetime(2026, 11, 4, tzinfo=timezone.utc), "sector": "salud", "indice": 50, "nivel": 3,
                "lead_score": 75, "estado": "registrado", "organizacion_id": None, "nombre": self.nombre,
                "organizacion": "Empresa SAS", "correo": "ana@empresa.co"}

    def listar(self, filtros: Filtros, pagina: int, por_pagina: int) -> dict:
        self.filtros, self.paginacion = filtros, (pagina, por_pagina)
        return {"total": 1, "diagnosticos": [self._fila()]}

    def detalle(self, diagnostico_id: str) -> dict | None:
        if diagnostico_id != ID:
            return None
        return {**self._fila(), "cargo": "Gerente", "ciudad": "Bogotá", "telefono": None, "respuestas": RESPUESTAS,
                "resultado": {"indice": 50}, "lead_score_inicial": 65, "peso_correo_verificado": 10, "versiones": {},
                "estado_informe": "pendiente", "estado_agenda": "sin_agendar", "convertido_por": None,
                "correo_verificado": None, "contenido_confirmado": None, "envios_detenidos": None,
                "autorizaciones": [], "citas": []}

    def convertir(self, diagnostico_id: str, convertido_por: str) -> str:
        if self.error_conversion:
            raise self.error_conversion
        self.convertidos.append((diagnostico_id, convertido_por))
        return ORG


@pytest.fixture(autouse=True)
def _configuracion(monkeypatch):
    monkeypatch.setattr(config, "admin_hash", HASH)
    monkeypatch.setattr(config, "sesion_secreto", SECRETO)
    monkeypatch.setattr(config, "admin_correo", "admin@ejemplo.co")
    sesion_admin.olvidar_revocadas()


@pytest.fixture
def repo() -> RepoFalso:
    return RepoFalso()


@pytest.fixture
def aplicacion(repo):
    app = crear_app(habilitar_consola=False)
    limitador = LimitadorPorIP(5, 900)
    app.dependency_overrides[admin.obtener_repositorio] = lambda: repo
    app.dependency_overrides[admin.obtener_limitador_login] = lambda: limitador
    app.dependency_overrides[admin.obtener_generador_pdf] = lambda: _pdf_falso
    return app


@pytest.fixture
def cliente(aplicacion) -> TestClient:
    return TestClient(aplicacion, base_url="https://testserver")


@pytest.fixture
def con_sesion(cliente) -> TestClient:
    assert _entrar(cliente).status_code == 303
    return cliente


LLAMADAS_PDF: list[dict] = []


def _pdf_falso(resultado, organizacion=None, fecha=None, url_agenda=None) -> bytes:
    LLAMADAS_PDF.append({"resultado": resultado, "organizacion": organizacion, "fecha": fecha})
    return b"%PDF-falso"


def _entrar(cliente: TestClient, contrasena: str = CONTRASENA, **kwargs):
    return cliente.post("/admin/login", data={"contrasena": contrasena}, follow_redirects=False, **kwargs)


def _rutas_con_sesion() -> list[tuple[str, str]]:
    esquema = crear_app(habilitar_consola=False).openapi()["paths"]
    rutas = [(metodo.upper(), ruta.replace("{diagnostico_id}", ID)) for ruta, metodos in esquema.items()
             for metodo in metodos if ruta.startswith("/admin/") and ruta != "/admin/login"]
    assert len(rutas) >= 7
    return rutas


# --- Sin sesión: 401 en todo /admin salvo el inicio de sesión --------------------------------
@pytest.mark.parametrize("metodo, ruta", _rutas_con_sesion())
def test_sin_sesion_toda_ruta_responde_401(cliente, repo, metodo, ruta):
    respuesta = cliente.request(metodo, ruta, follow_redirects=False)
    assert respuesta.status_code == 401
    assert "ana@empresa.co" not in respuesta.text and repo.convertidos == []


def test_el_inicio_de_sesion_es_lo_unico_abierto(cliente):
    assert cliente.get("/admin/login").status_code == 200


def test_admin_sin_barra_termina_en_401_sin_sesion(cliente):
    assert cliente.get("/admin").status_code == 401


def test_sin_sesion_un_id_invalido_tambien_da_401(cliente):
    assert cliente.get("/admin/diagnosticos/no-es-uuid").status_code == 401


def test_un_navegador_sin_sesion_ve_el_formulario_con_401(cliente):
    respuesta = cliente.get("/admin/", headers=HTML)
    assert respuesta.status_code == 401
    assert 'action="/admin/login"' in respuesta.text and respuesta.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("cookie", ["", "basura", "a.b", "a.b.c", f"id.{2**40}.firma"])
def test_una_cookie_inventada_da_401(cliente, cookie):
    cliente.cookies.set("alix_admin", cookie, domain="testserver", path="/admin")
    assert cliente.get("/admin/diagnosticos").status_code == 401


def test_una_cookie_alterada_da_401(con_sesion):
    token = con_sesion.cookies["alix_admin"]
    id_sesion, expira, firma = token.split(".")
    con_sesion.cookies.clear()
    con_sesion.cookies.set("alix_admin", f"{id_sesion}.{int(expira) + 9999}.{firma}", domain="testserver", path="/admin")
    assert con_sesion.get("/admin/diagnosticos").status_code == 401


def test_una_sesion_firmada_con_otro_secreto_da_401(con_sesion, monkeypatch):
    monkeypatch.setattr(config, "sesion_secreto", "o" * 40)
    assert con_sesion.get("/admin/diagnosticos").status_code == 401


def test_una_sesion_vencida_no_vale():
    ahora = datetime(2026, 11, 5, tzinfo=timezone.utc)
    token = sesion_admin.crear(ahora)
    assert sesion_admin.valida(token, ahora + timedelta(hours=config.alix_sesion_horas - 1))
    assert not sesion_admin.valida(token, ahora + timedelta(hours=config.alix_sesion_horas))


def test_un_enlace_de_correo_no_sirve_como_sesion(monkeypatch):
    from app.seguridad import enlaces
    monkeypatch.setattr(config, "enlaces_secreto", SECRETO)   # aun con el mismo secreto
    token = enlaces.firmar("detener", ID, datetime.now(timezone.utc) + timedelta(days=1))
    assert not sesion_admin.valida(token)


# --- Inicio y cierre de sesión ------------------------------------------------------------------
def test_entrar_deja_una_cookie_protegida(cliente):
    respuesta = _entrar(cliente)
    assert respuesta.status_code == 303 and respuesta.headers["location"] == "/admin/"
    cookie = respuesta.headers["set-cookie"].lower()
    for atributo in ("httponly", "secure", "samesite=strict", "path=/admin", "max-age="):
        assert atributo in cookie


def test_contrasena_incorrecta_da_401_sin_cookie(cliente):
    respuesta = _entrar(cliente, "otra")
    assert respuesta.status_code == 401 and "set-cookie" not in respuesta.headers
    assert "otra" not in respuesta.text


def test_formulario_sin_contrasena_da_401(cliente):
    assert cliente.post("/admin/login", data={}).status_code == 401


def test_el_cuerpo_gigante_se_rechaza(cliente):
    assert cliente.post("/admin/login", data={"contrasena": "x" * 70_000}).status_code == 413


def test_el_sexto_intento_se_bloquea_aunque_la_contrasena_sea_correcta(cliente):
    for _ in range(5):
        assert _entrar(cliente, "mala").status_code == 401
    respuesta = _entrar(cliente)
    assert respuesta.status_code == 429 and respuesta.headers["retry-after"] == "900"
    assert "set-cookie" not in respuesta.headers


def test_una_cabecera_falsa_no_evade_el_limite(cliente):
    for i in range(5):
        cabecera = {"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.7"}
        assert _entrar(cliente, "mala", headers=cabecera).status_code == 401
    assert _entrar(cliente, "mala", headers={"X-Forwarded-For": "10.9.9.9, 203.0.113.7"}).status_code == 429


@pytest.mark.parametrize("campo, valor", [("admin_hash", ""), ("sesion_secreto", ""), ("sesion_secreto", "corto"),
                                          ("admin_correo", "")])
def test_sin_configuracion_no_se_puede_entrar(cliente, monkeypatch, campo, valor):
    monkeypatch.setattr(config, campo, valor)
    assert _entrar(cliente).status_code == 503


def test_un_hash_mal_formado_no_abre_la_sesion(cliente, monkeypatch):
    monkeypatch.setattr(config, "admin_hash", "no-es-un-hash")
    assert _entrar(cliente).status_code == 503


@pytest.mark.parametrize("campo", ["sesion_secreto", "admin_hash"])
def test_sin_configuracion_una_cookie_antigua_no_vale(con_sesion, monkeypatch, campo):
    monkeypatch.setattr(config, campo, "")
    assert con_sesion.get("/admin/diagnosticos").status_code == 401


def test_salir_revoca_la_sesion_aunque_se_guarde_la_cookie(con_sesion):
    token = con_sesion.cookies["alix_admin"]
    respuesta = con_sesion.post("/admin/logout", follow_redirects=False)
    assert respuesta.status_code == 303 and respuesta.headers["location"] == "/admin/login"
    assert "max-age=0" in respuesta.headers["set-cookie"].lower()
    con_sesion.cookies.clear()
    con_sesion.cookies.set("alix_admin", token, domain="testserver", path="/admin")
    assert con_sesion.get("/admin/diagnosticos").status_code == 401


def test_salir_por_get_no_existe(con_sesion):
    assert con_sesion.get("/admin/logout").status_code == 405


# --- Cabeceras ------------------------------------------------------------------------------------
@pytest.mark.parametrize("ruta", ["/admin/", "/admin/diagnosticos", f"/admin/diagnosticos/{ID}",
                                  f"/admin/diagnosticos/{ID}/ver", f"/admin/diagnosticos/{ID}/informe.pdf"])
def test_todas_las_respuestas_llevan_cabeceras_de_datos_privados(con_sesion, ruta):
    h = con_sesion.get(ruta).headers
    assert h["cache-control"] == "no-store" and h["x-robots-tag"] == "noindex"
    assert h["x-frame-options"] == "DENY" and h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer"
    assert "default-src 'none'" in h["content-security-policy"] and "script-src" not in h["content-security-policy"]


def test_admin_no_responde_a_otros_origenes(con_sesion):
    respuesta = con_sesion.get("/admin/diagnosticos", headers={"Origin": "https://jherz.tech"})
    assert "access-control-allow-origin" not in respuesta.headers


# --- Listado --------------------------------------------------------------------------------------
def test_el_listado_trae_el_lead_score_actual_y_la_paginacion(con_sesion, repo):
    cuerpo = con_sesion.get("/admin/diagnosticos").json()
    assert cuerpo["total"] == 1 and cuerpo["pagina"] == 1 and cuerpo["por_pagina"] == 50
    assert cuerpo["diagnosticos"][0]["lead_score"] == 75
    assert repo.filtros == Filtros()


def test_los_filtros_llegan_al_repositorio(con_sesion, repo):
    respuesta = con_sesion.get("/admin/diagnosticos", params={
        "sector": "salud", "nivel": 3, "score_min": 70, "estado": "sesion_agendada", "pagina": 2, "por_pagina": 10})
    assert respuesta.status_code == 200
    assert repo.filtros == Filtros(sector="salud", nivel=3, score_min=70, estado="sesion_agendada")
    assert repo.paginacion == (2, 10)


def test_el_formulario_vacio_del_navegador_no_filtra(con_sesion, repo):
    assert con_sesion.get("/admin/?sector=&nivel=&score_min=&estado=").status_code == 200
    assert repo.filtros == Filtros()


@pytest.mark.parametrize("consulta", ["estado=inventado", "nivel=0", "nivel=6", "nivel=abc", "score_min=-1", "score_min=101",
                                      "pagina=0", "por_pagina=0", "por_pagina=101", "sector=" + "x" * 101])
def test_filtros_invalidos_dan_422(con_sesion, consulta):
    assert con_sesion.get(f"/admin/diagnosticos?{consulta}").status_code == 422


def test_la_vista_muestra_lead_score_y_filtros(con_sesion, repo):
    html = con_sesion.get("/admin/?score_min=70&estado=registrado", headers=HTML).text
    assert ">75<" in html and 'name="score_min"' in html and 'value="70"' in html
    for etiqueta in ("Registrado", "Informe entregado", "Informe no entregado", "Sesión agendada", "Educación"):
        assert etiqueta in html
    assert repo.filtros == Filtros(score_min=70, estado="registrado")


def test_la_vista_conserva_filtros_al_paginar(con_sesion, repo, monkeypatch):
    monkeypatch.setattr(repo, "listar", lambda f, p, n: {"total": 120, "diagnosticos": []})
    html = con_sesion.get("/admin/?sector=salud&pagina=2", headers=HTML).text
    assert "sector=salud&amp;pagina=1" in html and "sector=salud&amp;pagina=3" in html


def test_la_vista_escapa_lo_que_escribio_el_prospecto(con_sesion, repo):
    repo.nombre = XSS
    for ruta in ("/admin/", f"/admin/diagnosticos/{ID}/ver"):
        html = con_sesion.get(ruta, headers=HTML).text
        assert XSS not in html and "&lt;script&gt;" in html


def test_un_filtro_malicioso_se_escapa(con_sesion):
    html = con_sesion.get("/admin/", params={"sector": '"><script>x</script>'}).text
    assert "<script>x" not in html


# --- Detalle -------------------------------------------------------------------------------------
def test_el_detalle_trae_la_recomendacion_de_plan_sin_pedir_encuesta(con_sesion):
    cuerpo = con_sesion.get(f"/admin/diagnosticos/{ID}").json()
    assert cuerpo["recomendacion_plan"]["recomendado"] in metodologia.planes()
    assert cuerpo["lead_score"] == 75 and cuerpo["lead_score_inicial"] == 65


def test_la_vista_de_detalle_trae_recomendacion_y_boton_de_convertir(con_sesion):
    html = con_sesion.get(f"/admin/diagnosticos/{ID}/ver").text
    assert "Plan recomendado" in html and f'action="/admin/diagnosticos/{ID}/convertir"' in html


def test_detalle_inexistente_da_404(con_sesion):
    otro = str(uuid.uuid4())
    assert con_sesion.get(f"/admin/diagnosticos/{otro}").status_code == 404
    assert con_sesion.get(f"/admin/diagnosticos/{otro}/ver").status_code == 404


def test_con_sesion_un_id_invalido_da_422(con_sesion):
    assert con_sesion.get("/admin/diagnosticos/no-es-uuid").status_code == 422


# --- Convertir -------------------------------------------------------------------------------------
def test_convertir_registra_quien_lo_hizo(con_sesion, repo):
    respuesta = con_sesion.post(f"/admin/diagnosticos/{ID}/convertir")
    assert respuesta.status_code == 201
    assert respuesta.json() == {"organizacion_id": ORG, "diagnostico_id": ID, "convertido_por": "admin@ejemplo.co"}
    assert repo.convertidos == [(ID, "admin@ejemplo.co")]


def test_convertir_desde_el_navegador_vuelve_al_detalle(con_sesion):
    respuesta = con_sesion.post(f"/admin/diagnosticos/{ID}/convertir", headers=HTML, follow_redirects=False)
    assert respuesta.status_code == 303 and respuesta.headers["location"] == f"/admin/diagnosticos/{ID}/ver"


def test_convertir_dos_veces_da_409_con_la_organizacion(con_sesion, repo):
    repo.error_conversion = DiagnosticoYaConvertido(ORG)
    respuesta = con_sesion.post(f"/admin/diagnosticos/{ID}/convertir")
    assert respuesta.status_code == 409 and respuesta.json()["detail"]["organizacion_id"] == ORG


def test_un_diagnostico_sin_datos_no_se_convierte(con_sesion, repo):
    repo.error_conversion = DiagnosticoSinDatos()
    assert con_sesion.post(f"/admin/diagnosticos/{ID}/convertir").status_code == 409


def test_convertir_por_get_no_existe(con_sesion, repo):
    assert con_sesion.get(f"/admin/diagnosticos/{ID}/convertir").status_code == 405
    assert repo.convertidos == []


def test_convertir_inexistente_da_404(con_sesion, repo):
    repo.error_conversion = LookupError()
    assert con_sesion.post(f"/admin/diagnosticos/{ID}/convertir").status_code == 404


# --- PDF -------------------------------------------------------------------------------------------
def test_el_pdf_se_regenera_y_se_descarga(con_sesion):
    LLAMADAS_PDF.clear()
    respuesta = con_sesion.get(f"/admin/diagnosticos/{ID}/informe.pdf")
    assert respuesta.status_code == 200 and respuesta.content == b"%PDF-falso"
    assert respuesta.headers["content-type"] == "application/pdf"
    assert respuesta.headers["content-disposition"] == f'attachment; filename="informe-{ID}.pdf"'
    assert LLAMADAS_PDF[0]["organizacion"] == "Empresa SAS" and LLAMADAS_PDF[0]["resultado"] == {"indice": 50}
    assert LLAMADAS_PDF[0]["fecha"].isoformat() == "2026-11-03"     # 00:00 UTC es el día anterior en Colombia


def test_el_pdf_de_un_diagnostico_inexistente_da_404(con_sesion):
    assert con_sesion.get(f"/admin/diagnosticos/{uuid.uuid4()}/informe.pdf").status_code == 404


# --- Superficie ------------------------------------------------------------------------------------
def test_con_la_consola_apagada_no_se_carga_el_agente():
    codigo = "import sys, app.main; sys.exit(any(m.startswith('app.agente') for m in sys.modules))"
    resultado = subprocess.run([sys.executable, "-c", codigo], cwd=Path(__file__).parents[1])
    assert resultado.returncode == 0
