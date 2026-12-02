"""Migración y repositorio del diagnóstico público (spec 001, T07). Requieren Postgres:

    ALIX_DB_PRUEBAS_URL=postgresql://alix:alix@localhost:5433/alix  python -m pytest -m db

Se crea una base temporal, se migra desde cero y se borra al final: no toca la base de trabajo.
Sin ALIX_DB_PRUEBAS_URL las pruebas se omiten.
"""
import os
import uuid
from urllib.parse import urlsplit, urlunsplit

import psycopg
from psycopg.rows import dict_row
import pytest

from app.db.migrar import BASE, migrar
from app.db.repositorio_publico import RepositorioPublico
from app.diagnostico.motor import diagnosticar

pytestmark = pytest.mark.db
URL_ADMIN = os.environ.get("ALIX_DB_PRUEBAS_URL")

RESPUESTAS = {"ctx_sector": "Salud", "ctx_tamano": "51-200", "ctx_rol": "Gerencia o dirección",
              "ctx_objetivo": "Decidir con datos", "ctx_dolores": ["Agendamiento y citas"],
              "ctx_plazo": "0–3 meses",
              **{f"{p}_{i}": 2 for p in ("est", "pro", "dat", "tec", "tal", "cul", "cli") for i in (1, 2)},
              "ia_1": 2, "ia_2": 2, "ia_3": 2}
REGISTRO = {"correo": "ana@ejemplo.co", "nombre": "Ana Prueba", "organizacion": "Clínica Ficticia",
            "cargo": "Gerente", "ciudad": "Barranquilla", "telefono": None}
AUTORIZACIONES = [
    {"finalidad": "informe_y_contacto", "version_politica": "2026-12-01", "aceptada": True,
     "texto_mostrado": "Autorizo el tratamiento de mis datos para recibir el informe y ser contactado."},
    {"finalidad": "contenido_futuro", "version_politica": "2026-12-01", "aceptada": False,
     "texto_mostrado": "Quiero recibir contenido de JHERZ.TECH."},
]


@pytest.fixture(scope="module")
def url():
    if not URL_ADMIN:
        pytest.skip("ALIX_DB_PRUEBAS_URL no está definida")
    nombre = f"alix_pruebas_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(URL_ADMIN, autocommit=True) as con:
        con.execute(f"CREATE DATABASE {nombre}")
    partes = urlsplit(URL_ADMIN)
    yield urlunsplit(partes._replace(path=f"/{nombre}"))
    with psycopg.connect(URL_ADMIN, autocommit=True) as con:
        con.execute(f"DROP DATABASE {nombre} WITH (FORCE)")


@pytest.fixture(scope="module")
def repo(url):
    migrar(url)
    return RepositorioPublico(url)


def _registrar(repo, clave=None, **cambios):
    resultado = diagnosticar(RESPUESTAS)
    return repo.registrar_diagnostico(clave or str(uuid.uuid4()), RESPUESTAS, resultado, 77,
                                      {**REGISTRO, **cambios}, AUTORIZACIONES)


def test_migrar_desde_cero_y_es_idempotente(url):
    primera = migrar(url)
    assert primera[0] == BASE and "001_diagnostico_publico" in primera
    assert migrar(url) == []                                  # 2.ª corrida: nada pendiente
    with psycopg.connect(url) as con:
        tablas = {f[0] for f in con.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
    assert {"organizaciones", "prospectos", "autorizaciones", "diagnosticos", "trabajos", "citas",
            "eventos_embudo", "solicitudes_titular", "migraciones"} <= tablas


def test_base_existente_solo_se_registra(url):
    with psycopg.connect(url, autocommit=True) as con:
        con.execute("DELETE FROM migraciones WHERE version = %s", (BASE,))
    assert migrar(url) == []                                  # no reaplica esquema.sql
    with psycopg.connect(url) as con:
        assert con.execute("SELECT 1 FROM migraciones WHERE version = %s", (BASE,)).fetchone()


def test_registro_guarda_diagnostico_version_y_evidencia(repo):
    r = _registrar(repo)
    assert r["nuevo"] is True
    d = repo.diagnostico(r["id"])
    assert (d["sector"], d["lead_score"], d["estado_informe"]) == ("Salud", 77, "pendiente")
    assert d["indice"] == d["resultado"]["indice"] and d["nivel"] == d["resultado"]["nivel"]
    assert d["versiones"]["motor"] and d["versiones"]["encuesta"]["version"] == 3     # REQ-5.6
    evidencia = repo.autorizaciones(d["prospecto_id"])                                 # REQ-3.4
    assert {(a["finalidad"], a["aceptada"]) for a in evidencia} >= {("informe_y_contacto", True),
                                                                     ("contenido_futuro", False)}
    assert all(a["texto_mostrado"] and a["version_politica"] and a["fecha"].tzinfo for a in evidencia)


def test_idempotencia_un_diagnostico_y_sus_trabajos(repo):
    clave = str(uuid.uuid4())
    primero, segundo = _registrar(repo, clave), _registrar(repo, clave)
    assert primero["nuevo"] and not segundo["nuevo"] and primero["id"] == segundo["id"]
    assert [t["tipo"] for t in repo.trabajos_de(primero["id"])] == ["enviar_informe", "notificar_admin"]


def test_trabajos_sin_datos_personales(repo):
    r = _registrar(repo)
    for t in repo.trabajos_de(r["id"]):
        assert set(t["payload"]) == {"diagnostico_id"}
        assert REGISTRO["correo"] not in str(t["payload"])


def test_mismo_correo_reutiliza_el_prospecto(repo):
    a = repo.diagnostico(_registrar(repo, correo="Repite@Ejemplo.co")["id"])
    b = repo.diagnostico(_registrar(repo, correo="repite@ejemplo.co", ciudad="Bogotá")["id"])   # citext
    assert a["prospecto_id"] == b["prospecto_id"] and a["id"] != b["id"]


def test_lead_score_fuera_de_rango_se_rechaza(repo):
    with pytest.raises(psycopg.errors.CheckViolation):
        repo.registrar_diagnostico(str(uuid.uuid4()), RESPUESTAS, diagnosticar(RESPUESTAS), 150,
                                   REGISTRO, AUTORIZACIONES)


def test_api_publica_contra_postgres(repo):
    """POST /publico/diagnosticos con el repositorio real: 201, luego 409 con la misma clave."""
    from fastapi.testclient import TestClient

    from app import metodologia
    from app.api import publico
    from app.main import crear_app

    app = crear_app(habilitar_consola=False)
    app.dependency_overrides[publico.obtener_repo] = lambda: repo
    app.dependency_overrides[publico.obtener_verificador] = lambda: (lambda token, ip: True)
    cliente = TestClient(app)
    cuerpo = {"respuestas": RESPUESTAS, "registro": {**REGISTRO, "correo": "api@ejemplo.co"},
              "consentimiento": {"acepta_tratamiento": True, "acepta_contenido": False,
                                 "version_politica": metodologia.consentimiento()["vigente"]},
              "turnstile_token": "x", "campo_trampa": ""}
    clave = str(uuid.uuid4())
    primero = cliente.post("/publico/diagnosticos", json=cuerpo, headers={"Idempotency-Key": clave})
    segundo = cliente.post("/publico/diagnosticos", json=cuerpo, headers={"Idempotency-Key": clave})
    assert (primero.status_code, segundo.status_code) == (201, 409)
    assert primero.json() == segundo.json()
    d = repo.diagnostico(primero.json()["diagnostico_id"])
    assert d["lead_score"] == 100 and len(repo.trabajos_de(d["id"])) == 2     # Salud 51-200, Gerencia, 0–3, nivel 2
    assert {a["finalidad"] for a in repo.autorizaciones(d["prospecto_id"])} >= {"informe_y_contacto", "contenido_futuro"}


class _Proveedor:
    def __init__(self, falla=False):
        self.falla, self.enviados = falla, []

    def enviar(self, c):
        from app.notificaciones.correo import ErrorEnvio
        if self.falla:
            raise ErrorEnvio("Resend respondió HTTP 503")
        self.enviados.append(c.para)
        return "id"


def _vaciar_trabajos(url):
    with psycopg.connect(url, autocommit=True) as con:
        con.execute("UPDATE trabajos SET estado = 'hecho' WHERE estado = 'pendiente'")


def test_outbox_contra_postgres(repo, url, monkeypatch):
    from app.config import config
    from app.notificaciones.worker import Servicios, procesar_pendientes
    monkeypatch.setattr(config, "admin_correo", "admin@jherz.tech")
    _vaciar_trabajos(url)
    r = _registrar(repo, correo="outbox@ejemplo.co")
    p = _Proveedor()
    assert procesar_pendientes(repo, Servicios(p, generar_pdf=lambda d: b"%PDF")) == 2
    assert p.enviados == ["outbox@ejemplo.co", "admin@jherz.tech"]
    assert repo.diagnostico(r["id"])["estado_informe"] == "entregado"
    assert {t["estado"] for t in repo.trabajos_de(r["id"])} == {"hecho"}


def test_outbox_falla_y_programa_reintento(repo, url, monkeypatch):
    from app.config import config
    from app.notificaciones.worker import Servicios, procesar_pendientes
    monkeypatch.setattr(config, "admin_correo", "admin@jherz.tech")
    _vaciar_trabajos(url)
    r = _registrar(repo)
    procesar_pendientes(repo, Servicios(_Proveedor(falla=True), generar_pdf=lambda d: b"%PDF"))
    with psycopg.connect(url) as con:
        filas = con.execute("SELECT estado, intentos, ultimo_error, proximo_intento - now() > interval '50 seconds' "
                            "FROM trabajos WHERE payload->>'diagnostico_id' = %s", (str(r["id"]),)).fetchall()
    assert filas == [("pendiente", 1, "Resend respondió HTTP 503", True)] * 2     # 1 min de espera
    assert procesar_pendientes(repo, Servicios(_Proveedor(), generar_pdf=lambda d: b"%PDF")) == 0  # aún no vence


def test_skip_locked_dos_workers_no_toman_el_mismo(repo, url):
    _vaciar_trabajos(url)
    _registrar(repo)                                          # 2 trabajos pendientes
    with repo.siguiente_trabajo() as uno:
        with repo.siguiente_trabajo() as dos:
            with repo.siguiente_trabajo() as tres:
                assert uno and dos and uno.id != dos.id
                assert tres is None                           # los dos están bloqueados


# --- Agenda y recordatorio (T11) -----------------------------------------------------------------
def _recordatorios(repo, diagnostico_id) -> int:
    return sum(t["tipo"] == "recordatorio" for t in repo.trabajos_de(diagnostico_id))


def _creado(repo, diagnostico_id):
    return repo.diagnostico(diagnostico_id)["creado"]


def test_cita_se_asocia_y_actualiza_por_referencia(repo):
    from datetime import datetime, timezone
    d = _registrar(repo)["id"]
    inicio = datetime(2026, 12, 5, 15, tzinfo=timezone.utc)
    assert repo.registrar_agenda(str(d), "cal-a1", inicio, "agendada", "agendada")
    assert repo.registrar_agenda(str(d), "cal-a1", inicio, "cancelada", "cancelada")     # mismo uid
    citas = repo.citas(d)
    assert len(citas) == 1 and citas[0]["estado"] == "cancelada"
    assert repo.diagnostico(d)["estado_agenda"] == "cancelada"
    assert repo.registrar_agenda(str(uuid.uuid4()), "cal-x", inicio, "agendada", "agendada") is False


def test_recordatorio_unico_a_los_3_dias_con_reloj_inyectado(repo):
    from datetime import timedelta
    d = _registrar(repo)["id"]
    creado = _creado(repo, d)
    repo.encolar_recordatorios(creado + timedelta(days=2, hours=23), 3, "informe_y_contacto")
    assert _recordatorios(repo, d) == 0                                   # aún no cumple 3 días
    repo.encolar_recordatorios(creado + timedelta(days=3), 3, "informe_y_contacto")
    assert _recordatorios(repo, d) == 1
    repo.encolar_recordatorios(creado + timedelta(days=10), 3, "informe_y_contacto")
    assert _recordatorios(repo, d) == 1                                   # único (índice de 002)


def test_sin_autorizacion_comercial_no_hay_recordatorio(repo, url):
    from datetime import timedelta
    d = _registrar(repo, correo="sin-contacto@ejemplo.co")["id"]
    with psycopg.connect(url, autocommit=True) as con:
        con.execute("UPDATE autorizaciones SET aceptada = false WHERE finalidad = 'informe_y_contacto' AND "
                    "prospecto_id = (SELECT prospecto_id FROM diagnosticos WHERE id = %s)", (d,))
    repo.encolar_recordatorios(_creado(repo, d) + timedelta(days=4), 3, "informe_y_contacto")
    assert _recordatorios(repo, d) == 0


def test_agendado_o_suprimido_no_recibe_recordatorio(repo, url):
    from datetime import datetime, timedelta, timezone
    agendado = _registrar(repo, correo="agendo@ejemplo.co")["id"]
    repo.registrar_agenda(str(agendado), f"cal-{agendado}", datetime(2026, 12, 9, tzinfo=timezone.utc),
                          "agendada", "agendada")
    suprimido = _registrar(repo, correo="suprimido@ejemplo.co")["id"]
    with psycopg.connect(url, autocommit=True) as con:
        con.execute("UPDATE prospectos SET suprimido = now() WHERE correo = 'suprimido@ejemplo.co'")
    for d in (agendado, suprimido):
        repo.encolar_recordatorios(_creado(repo, d) + timedelta(days=4), 3, "informe_y_contacto")
        assert _recordatorios(repo, d) == 0


def test_eventos_del_embudo_sin_datos_personales(repo):
    """POST /publico/eventos contra Postgres: la fila solo tiene tipo, sesión, sección y fecha."""
    from fastapi.testclient import TestClient

    from app import metodologia
    from app.api import publico
    from app.main import crear_app

    app = crear_app(habilitar_consola=False)
    app.dependency_overrides[publico.obtener_repo] = lambda: repo
    cliente = TestClient(app)
    sesion = str(uuid.uuid4())
    seccion = metodologia.encuesta()["secciones"][2]["titulo"]
    assert cliente.post("/publico/eventos", json={"tipo": "inicio", "sesion": sesion}).status_code == 204
    r = cliente.post("/publico/eventos", json={"tipo": "abandono", "sesion": sesion, "seccion": seccion},
                     headers={"X-Forwarded-For": "203.0.113.7"})
    assert r.status_code == 204
    filas = repo.eventos(sesion)
    assert [(f["tipo"], f["seccion"]) for f in filas] == [("inicio", None), ("abandono", seccion)]
    assert set(filas[0]) == {"id", "tipo", "sesion", "seccion", "creado"}
    assert "203.0.113.7" not in repr(filas)


# --- Administración (T13) ---------------------------------------------------------------------
def _registrar_en(repo, sector: str, lead_score: int, **cambios) -> str:
    respuestas = {**RESPUESTAS, "ctx_sector": sector, **cambios}
    correo = f"{uuid.uuid4().hex[:10]}@ejemplo.co"
    return str(repo.registrar_diagnostico(str(uuid.uuid4()), respuestas, diagnosticar(respuestas), lead_score,
                                          {**REGISTRO, "correo": correo}, AUTORIZACIONES)["id"])


def test_admin_filtros_contra_postgres(repo, url):
    from app.db.repositorio_admin import RepositorioAdmin

    repo = RepositorioAdmin(url)
    alto = _registrar_en(repo, "Agro", 90)
    bajo = _registrar_en(repo, "Agro", 20)
    agendado = _registrar_en(repo, "Agro", 60)
    repo.registrar_agenda(agendado, f"cal-{uuid.uuid4()}", "2026-12-10T15:00:00+00:00", "agendada", "agendada")

    def ids(**filtros):
        return [str(d["id"]) for d in repo.listar_diagnosticos(**filtros)["diagnosticos"]]

    assert set(ids(sector="Agro")) == {alto, bajo, agendado}
    assert set(ids(sector="Agro", score_min=50)) == {alto, agendado}
    assert ids(sector="Agro", estado="sesion_agendada") == [agendado]
    assert set(ids(sector="Agro", estado="registrado")) == {alto, bajo, agendado}   # informe aún pendiente
    assert ids(sector="Agro", estado="informe_entregado") == []
    nivel = repo.diagnostico(alto)["nivel"]
    assert set(ids(sector="Agro", nivel=nivel)) == {alto, bajo, agendado}      # mismas respuestas, mismo nivel
    assert ids(sector="Agro", nivel=5 if nivel != 5 else 1) == []
    pagina = repo.listar_diagnosticos(sector="Agro", pagina=2, por_pagina=2)
    assert pagina["total"] == 3 and len(pagina["diagnosticos"]) == 1


def test_convertir_crea_organizacion_y_recomienda_plan_sin_repetir_encuesta(repo, url, monkeypatch):
    """REQ-10.1, 10.2 de punta a punta: /admin convierte y la consola recomienda el plan."""
    from fastapi.testclient import TestClient

    from app.api import admin
    from app.config import config
    from app.db.repositorio import Repositorio
    from app.db.repositorio_admin import RepositorioAdmin, YaConvertido
    from app.main import crear_app
    from app.rutas.criticidad import desde_respuestas
    from app.seguridad.sesion_admin import SesionesAdmin

    monkeypatch.setattr(config, "database_url", url)      # la consola usa la base de la prueba
    repo = RepositorioAdmin(url)
    diagnostico_id = _registrar_en(repo, "Educación", 70, ctx_dolores=["Pedidos y ventas", "Inventario y compras"])
    app = crear_app(habilitar_consola=True)
    sesiones = SesionesAdmin()
    app.dependency_overrides[admin.obtener_repo] = lambda: repo
    app.dependency_overrides[admin.obtener_sesiones] = lambda: sesiones
    cliente = TestClient(app, base_url="https://testserver")
    cliente.cookies.set("__Host-alix_admin", sesiones.abrir("jacob"))

    r = cliente.post(f"/admin/diagnosticos/{diagnostico_id}/convertir")
    assert r.status_code == 201, r.text
    org = r.json()["organizacion_id"]

    d = repo.diagnostico(diagnostico_id)
    assert str(d["organizacion_id"]) == org and d["convertido_por"] == "jacob"
    copia = Repositorio(org)
    assert copia.organizacion()["plan"] is None and copia.organizacion()["sector"] == "Educación"
    assert copia.organizacion()["nombre"] == REGISTRO["organizacion"]
    respuestas = copia.respuestas()
    assert respuestas["ctx_dolores"] == ["Pedidos y ventas", "Inventario y compras"]
    assert copia.rutas() and copia.registros("encuesta_completa")[0]["fuente"] == f"diagnostico_publico:{diagnostico_id}"

    rec = cliente.get(f"/organizaciones/{org}/recomendacion-plan")
    assert rec.status_code == 200
    esperado = desde_respuestas({**RESPUESTAS, "ctx_sector": "Educación",
                                 "ctx_dolores": ["Pedidos y ventas", "Inventario y compras"]})["recomendacion_plan"]
    assert rec.json() == esperado

    assert cliente.post(f"/admin/diagnosticos/{diagnostico_id}/convertir").status_code == 409
    with pytest.raises(YaConvertido):
        repo.convertir(diagnostico_id, "otro")


# --- Derechos del titular (T14, REQ-8.2) ------------------------------------------------------
def _titular_con_diagnosticos(repo, correo: str, n: int = 2) -> list[str]:
    respuestas = {**RESPUESTAS, "ctx_dolor": "Soy Ana Prueba, cédula 123, y digito todo a mano"}
    return [str(repo.registrar_diagnostico(str(uuid.uuid4()), respuestas, diagnosticar(respuestas), 50,
                                           {**REGISTRO, "correo": correo}, AUTORIZACIONES)["id"]) for _ in range(n)]


def _contar(url, sql, *params) -> int:
    with psycopg.connect(url) as con:
        return con.execute(sql, params).fetchone()[0]


def test_supresion_borra_pii_y_conserva_respuestas_anonimizadas(repo, url):
    from app.db.repositorio_admin import RepositorioAdmin, SolicitudYaResuelta

    admin = RepositorioAdmin(url)
    correo = f"suprimir-{uuid.uuid4().hex[:6]}@ejemplo.co"
    ids = _titular_con_diagnosticos(admin, correo)
    otro = _titular_con_diagnosticos(admin, f"otro-{uuid.uuid4().hex[:6]}@ejemplo.co", 1)[0]
    prospecto = admin.diagnostico(ids[0])["prospecto_id"]
    admin.registrar_agenda(ids[0], f"cal-{uuid.uuid4()}", "2026-12-10T15:00:00+00:00", "agendada", "agendada")
    solicitud = admin.registrar_solicitud_titular(correo.upper(), "supresion", "Borren mis datos")
    assert [t["tipo"] for t in _trabajos_de_solicitud(url, solicitud)] == ["acuse_derechos", "aviso_derechos"]

    r = admin.resolver_solicitud(solicitud, "resuelta", "jacob", True, ["ctx_dolor"])
    assert r == {"id": solicitud, "tipo": "supresion", "estado": "resuelta", "diagnosticos_anonimizados": 2}

    assert _contar(url, "SELECT count(*) FROM prospectos WHERE correo = %s", correo) == 0
    assert _contar(url, "SELECT count(*) FROM autorizaciones WHERE prospecto_id = %s", prospecto) == 0
    for i in ids:
        d = admin.diagnostico(i)
        assert d["prospecto_id"] is None
        assert "ctx_dolor" not in d["respuestas"]
        assert d["respuestas"] == RESPUESTAS                                   # sin el texto libre
        assert d["resultado"]["indice"] == d["indice"]                         # el resultado se conserva
        datos = admin.datos_diagnostico(i)
        assert datos["suprimido"] is not None and datos["correo"] is None and datos["nombre"] is None
        assert {t["estado"] for t in admin.trabajos_de(i) if t["tipo"] == "enviar_informe"} == {"hecho"}
    assert len(admin.citas(ids[0])) == 1                                       # la cita no tiene PII
    assert admin.diagnostico(otro)["prospecto_id"] is not None                 # el otro titular no se toca

    s = admin.solicitud_titular(solicitud)
    assert s["estado"] == "resuelta" and s["resuelto_por"] == "jacob" and s["resuelto"] is not None
    with pytest.raises(SolicitudYaResuelta):
        admin.resolver_solicitud(solicitud, "resuelta", "jacob", True, ["ctx_dolor"])
    assert all(str(d["id"]) not in ids or d["suprimido"]
               for d in admin.listar_diagnosticos(sector="Salud", por_pagina=100)["diagnosticos"])


def _trabajos_de_solicitud(url, solicitud_id):
    with psycopg.connect(url, row_factory=dict_row) as con:
        return con.execute("SELECT * FROM trabajos WHERE payload->>'solicitud_id' = %s ORDER BY id",
                           (solicitud_id,)).fetchall()


def test_supresion_sin_conservar_respuestas_borra_los_diagnosticos(repo, url):
    from app.db.repositorio_admin import RepositorioAdmin

    admin = RepositorioAdmin(url)
    correo = f"borrar-{uuid.uuid4().hex[:6]}@ejemplo.co"
    ids = _titular_con_diagnosticos(admin, correo)
    admin.registrar_agenda(ids[0], f"cal-{uuid.uuid4()}", "2026-12-10T15:00:00+00:00", "agendada", "agendada")
    solicitud = admin.registrar_solicitud_titular(correo, "supresion", None)
    assert admin.resolver_solicitud(solicitud, "resuelta", "jacob", False, ["ctx_dolor"])["diagnosticos_anonimizados"] == 2
    assert all(admin.diagnostico(i) is None for i in ids)
    assert _contar(url, "SELECT count(*) FROM trabajos WHERE payload->>'diagnostico_id' = ANY(%s)", ids) == 0


def test_rechazar_o_resolver_otra_solicitud_no_borra_nada(repo, url):
    from app.db.repositorio_admin import RepositorioAdmin

    admin = RepositorioAdmin(url)
    correo = f"conserva-{uuid.uuid4().hex[:6]}@ejemplo.co"
    ids = _titular_con_diagnosticos(admin, correo, 1)
    for tipo, decision in (("supresion", "rechazada"), ("consulta", "resuelta"), ("actualizacion", "resuelta")):
        s = admin.registrar_solicitud_titular(correo, tipo, None)
        assert admin.resolver_solicitud(s, decision, "jacob", True, ["ctx_dolor"])["diagnosticos_anonimizados"] == 0
    assert admin.diagnostico(ids[0])["prospecto_id"] is not None
    assert "ctx_dolor" in admin.diagnostico(ids[0])["respuestas"]


def test_supresion_de_correo_sin_registros(repo, url):
    from app.db.repositorio_admin import RepositorioAdmin

    admin = RepositorioAdmin(url)
    s = admin.registrar_solicitud_titular("nunca-se-registro@ejemplo.co", "supresion", None)
    assert admin.resolver_solicitud(s, "resuelta", "jacob", True, ["ctx_dolor"])["diagnosticos_anonimizados"] == 0
