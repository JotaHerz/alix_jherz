"""T20: hallazgos de la revisión contra Postgres real (`pytest -m db`)."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.config import config
from app.db.repositorio_admin import RepositorioAdmin
from app.notificaciones import outbox
from test_db_publico import _ejecutar, _filas, _registro, base_migrada, repo, url  # noqa: F401  (fixtures)
from test_outbox_db import ProveedorFalso

pytestmark = pytest.mark.db

CORREO = "ana@empresa.co"


@pytest.fixture(autouse=True)
def _configuracion(monkeypatch):
    monkeypatch.setattr(config, "enlaces_secreto", "secreto")
    monkeypatch.setattr(config, "admin_correo", "admin@ejemplo.co")
    monkeypatch.setattr(config, "correo_hash_secreto", "secreto-del-hash")


@pytest.fixture
def admin_repo(url) -> RepositorioAdmin:
    return RepositorioAdmin(url)


def _pdf(*_a, **_k) -> bytes:
    return b"%PDF-falso"


def _procesar_todo(repo, proveedor) -> None:
    while outbox.procesar_siguiente(repo, proveedor, generar_pdf=_pdf):
        pass


# --- Supresión pendiente: no sale otro informe (REQ-8.1) ---------------------------------------------
def test_con_supresion_confirmada_pendiente_un_registro_nuevo_no_envia_informe(repo, url):
    proveedor = ProveedorFalso()
    primero = repo.registrar(_registro()).diagnostico_id
    _procesar_todo(repo, proveedor)
    repo.solicitar_supresion_por_enlace(primero)
    proveedor.enviados.clear()

    repo.registrar(_registro(clave="22222222-2222-2222-2222-222222222222"))
    _procesar_todo(repo, proveedor)

    assert proveedor.para("enviar_informe") == []
    omitidos = _filas(url, "SELECT estado FROM trabajos WHERE tipo = 'enviar_informe' ORDER BY id")
    assert omitidos[-1]["estado"] == "omitido"


def test_una_supresion_sin_confirmar_no_frena_el_informe(repo):
    """Un tercero no debe poder bloquear el informe de otro con solo pedir la supresión."""
    proveedor = ProveedorFalso()
    repo.registrar(_registro())
    _procesar_todo(repo, proveedor)
    proveedor.enviados.clear()
    repo.crear_solicitud(CORREO, "supresion", None)
    repo.registrar(_registro(clave="22222222-2222-2222-2222-222222222222"))
    _procesar_todo(repo, proveedor)
    assert len(proveedor.para("enviar_informe")) == 1


def test_una_supresion_ya_resuelta_no_frena_un_registro_posterior(repo, admin_repo, url):
    proveedor = ProveedorFalso()
    primero = repo.registrar(_registro()).diagnostico_id
    _procesar_todo(repo, proveedor)
    repo.solicitar_supresion_por_enlace(primero)
    solicitud = _filas(url, "SELECT id FROM solicitudes_titular")[0]["id"]
    admin_repo.resolver(str(solicitud), "admin@ejemplo.co")
    _procesar_todo(repo, proveedor)
    proveedor.enviados.clear()

    repo.registrar(_registro(clave="22222222-2222-2222-2222-222222222222"))
    _procesar_todo(repo, proveedor)
    assert len(proveedor.para("enviar_informe")) == 1     # [VALIDAR LEGAL D8] si debe consultarse el hash


# --- La supresión también corta los vínculos con los proveedores (REQ-8.2) --------------------------
def test_la_supresion_borra_citas_y_referencias_del_proveedor(repo, admin_repo, url):
    proveedor = ProveedorFalso()
    diagnostico = repo.registrar(_registro()).diagnostico_id
    _procesar_todo(repo, proveedor)
    repo.registrar_cita(diagnostico, "uid-cal-pasada", datetime.now(timezone.utc) - timedelta(days=2))
    repo.solicitar_supresion_por_enlace(diagnostico)
    _procesar_todo(repo, proveedor)
    assert _filas(url, "SELECT 1 FROM trabajos WHERE proveedor_ref IS NOT NULL")

    solicitud = _filas(url, "SELECT id FROM solicitudes_titular")[0]["id"]
    resultado = admin_repo.resolver(str(solicitud), "admin@ejemplo.co")

    assert _filas(url, "SELECT 1 FROM citas") == []
    assert _filas(url, "SELECT 1 FROM trabajos WHERE proveedor_ref IS NOT NULL") == []
    assert resultado["citas_por_cancelar"] == []


def test_la_supresion_avisa_de_la_cita_futura_que_hay_que_cancelar_en_cal(repo, admin_repo, url):
    diagnostico = repo.registrar(_registro()).diagnostico_id
    inicio = datetime.now(timezone.utc) + timedelta(days=3)
    repo.registrar_cita(diagnostico, "uid-cal-futura", inicio)
    repo.registrar_cita(diagnostico, "uid-cal-pasada", datetime.now(timezone.utc) - timedelta(days=3))
    repo.cancelar_cita("uid-cal-pasada")
    repo.solicitar_supresion_por_enlace(diagnostico)
    solicitud = _filas(url, "SELECT id FROM solicitudes_titular")[0]["id"]

    resultado = admin_repo.resolver(str(solicitud), "admin@ejemplo.co")

    assert [c["proveedor_ref"] for c in resultado["citas_por_cancelar"]] == ["uid-cal-futura"]
    assert _filas(url, "SELECT 1 FROM citas") == []


def test_una_cita_vigente_sin_fecha_tambien_se_avisa(repo, admin_repo, url):
    """Si la fecha del webhook fue ilegible, no se sabe si ya pasó: su identificador no debe perderse sin aviso."""
    diagnostico = repo.registrar(_registro()).diagnostico_id
    repo.registrar_cita(diagnostico, "uid-sin-fecha", None)
    repo.solicitar_supresion_por_enlace(diagnostico)
    solicitud = _filas(url, "SELECT id FROM solicitudes_titular")[0]["id"]
    assert [c["proveedor_ref"] for c in admin_repo.resolver(str(solicitud), "admin@ejemplo.co")["citas_por_cancelar"]] == ["uid-sin-fecha"]


def test_marcar_enviado_no_reescribe_la_referencia_tras_una_supresion(repo, admin_repo, url):
    """El envío tarda hasta 30 s fuera de la transacción: el administrador pudo resolver mientras tanto."""
    diagnostico = repo.registrar(_registro()).diagnostico_id
    trabajo = repo.reservar_trabajo()
    repo.solicitar_supresion_por_enlace(diagnostico)
    solicitud = _filas(url, "SELECT id FROM solicitudes_titular")[0]["id"]
    admin_repo.resolver(str(solicitud), "admin@ejemplo.co")
    repo.marcar_enviado(trabajo, "email-tardio")
    assert _filas(url, "SELECT estado, proveedor_ref FROM trabajos WHERE id = %s", trabajo["id"]) == [{"estado": "enviado", "proveedor_ref": None}]


def test_marcar_enviado_guarda_la_referencia_si_sigue_el_titular(repo, url):
    repo.registrar(_registro())
    trabajo = repo.reservar_trabajo()
    repo.marcar_enviado(trabajo, "email-1")
    assert _filas(url, "SELECT proveedor_ref FROM trabajos WHERE id = %s", trabajo["id"]) == [{"proveedor_ref": "email-1"}]


def test_la_vista_de_solicitudes_anticipa_citas_y_organizaciones_de_una_supresion_pendiente(repo, admin_repo, url):
    diagnostico = repo.registrar(_registro()).diagnostico_id
    repo.registrar_cita(diagnostico, "uid-futura", datetime.now(timezone.utc) + timedelta(days=2))
    organizacion = admin_repo.convertir(diagnostico, "admin@ejemplo.co")
    _ejecutar(url, "UPDATE organizaciones SET plan = 'profesional' WHERE id = %s", organizacion)
    repo.solicitar_supresion_por_enlace(diagnostico)
    fila = admin_repo.solicitudes()[0]
    assert [c["proveedor_ref"] for c in fila["citas_por_cancelar"]] == ["uid-futura"]
    assert fila["organizaciones_con_plan"] == [organizacion]


def test_una_consulta_pendiente_no_anticipa_nada(repo, admin_repo, url):
    diagnostico = repo.registrar(_registro()).diagnostico_id
    repo.registrar_cita(diagnostico, "uid-futura", datetime.now(timezone.utc) + timedelta(days=2))
    repo.crear_solicitud(CORREO, "consulta", None)
    repo.confirmar_solicitud(str(_filas(url, "SELECT id FROM solicitudes_titular")[0]["id"]))
    fila = admin_repo.solicitudes()[0]
    assert fila["citas_por_cancelar"] == [] and fila["organizaciones_con_plan"] == []


def test_la_supresion_no_toca_las_referencias_de_otro_titular(repo, admin_repo, url):
    proveedor = ProveedorFalso()
    ajeno = repo.registrar(_registro(correo="otro@empresa.co", clave="33333333-3333-3333-3333-333333333333")).diagnostico_id
    repo.registrar_cita(ajeno, "uid-ajena", datetime.now(timezone.utc) + timedelta(days=1))
    diagnostico = repo.registrar(_registro()).diagnostico_id
    _procesar_todo(repo, proveedor)
    antes = _filas(url, "SELECT count(*) AS n FROM trabajos WHERE proveedor_ref IS NOT NULL "
                        "AND payload->>'diagnostico_id' = %s", ajeno)[0]["n"]
    assert antes > 0
    repo.solicitar_supresion_por_enlace(diagnostico)
    solicitud = _filas(url, "SELECT id FROM solicitudes_titular")[0]["id"]
    admin_repo.resolver(str(solicitud), "admin@ejemplo.co")
    assert _filas(url, "SELECT proveedor_ref FROM citas") == [{"proveedor_ref": "uid-ajena"}]
    assert _filas(url, "SELECT count(*) AS n FROM trabajos WHERE proveedor_ref IS NOT NULL "
                       "AND payload->>'diagnostico_id' = %s", ajeno)[0]["n"] == antes


# --- Solicitudes sin confirmar: se borran a los 8 días -----------------------------------------------
def _envejecer_solicitudes(url, dias: float) -> None:
    _ejecutar(url, f"UPDATE solicitudes_titular SET creado = now() - interval '{dias} days'")


def test_se_purga_la_solicitud_sin_confirmar_vencida(repo, url):
    repo.registrar(_registro())
    repo.crear_solicitud(CORREO, "consulta", "texto libre")
    _envejecer_solicitudes(url, 8.1)
    assert repo.purgar_solicitudes_sin_confirmar(datetime.now(timezone.utc)) == 1
    assert _filas(url, "SELECT 1 FROM solicitudes_titular") == []


def test_sobrevive_mientras_el_enlace_puede_seguir_vigente(repo, url):
    repo.registrar(_registro())
    repo.crear_solicitud(CORREO, "consulta", "texto libre")
    _envejecer_solicitudes(url, 7.5)
    assert repo.purgar_solicitudes_sin_confirmar(datetime.now(timezone.utc)) == 0
    assert len(_filas(url, "SELECT 1 FROM solicitudes_titular")) == 1


def test_nunca_se_purga_una_confirmada(repo, url):
    repo.registrar(_registro())
    repo.crear_solicitud(CORREO, "consulta", "texto libre")
    solicitud = _filas(url, "SELECT id FROM solicitudes_titular")[0]["id"]
    repo.confirmar_solicitud(str(solicitud))
    _envejecer_solicitudes(url, 400)
    assert repo.purgar_solicitudes_sin_confirmar(datetime.now(timezone.utc)) == 0
    assert len(_filas(url, "SELECT 1 FROM solicitudes_titular")) == 1


def test_el_trabajo_de_una_solicitud_purgada_se_omite_sin_error(repo, url):
    proveedor = ProveedorFalso()
    repo.registrar(_registro())
    _procesar_todo(repo, proveedor)
    repo.crear_solicitud(CORREO, "consulta", None)
    _envejecer_solicitudes(url, 9)
    repo.purgar_solicitudes_sin_confirmar(datetime.now(timezone.utc))
    proveedor.enviados.clear()
    _procesar_todo(repo, proveedor)
    assert proveedor.para("confirmar_derechos") == []
    assert _filas(url, "SELECT estado FROM trabajos WHERE tipo = 'confirmar_derechos'") == [{"estado": "omitido"}]


def test_la_purga_borra_la_referencia_del_correo_de_confirmacion(repo, url):
    """Sin la fila, una supresión posterior ya no encontraría ese id de Resend."""
    proveedor = ProveedorFalso()
    repo.registrar(_registro())
    repo.crear_solicitud(CORREO, "consulta", None)
    _procesar_todo(repo, proveedor)
    assert _filas(url, "SELECT 1 FROM trabajos WHERE tipo = 'confirmar_derechos' AND proveedor_ref IS NOT NULL")
    _envejecer_solicitudes(url, 9)
    repo.purgar_solicitudes_sin_confirmar(datetime.now(timezone.utc))
    assert _filas(url, "SELECT proveedor_ref FROM trabajos WHERE tipo = 'confirmar_derechos'") == [{"proveedor_ref": None}]


def test_la_tarea_diaria_hace_recordatorios_y_purga(repo, url):
    from app.notificaciones.worker import tarea_diaria
    proveedor = ProveedorFalso()
    repo.registrar(_registro())
    _procesar_todo(repo, proveedor)
    _ejecutar(url, "UPDATE diagnosticos SET creado = now() - interval '10 days'")
    repo.crear_solicitud(CORREO, "consulta", None)
    _envejecer_solicitudes(url, 9)
    tarea_diaria(repo)(datetime.now(timezone.utc))
    assert _filas(url, "SELECT 1 FROM solicitudes_titular") == []
    assert len(_filas(url, "SELECT 1 FROM trabajos WHERE tipo = 'recordatorio'")) == 1


# --- Convertir: una respuesta opcional vacía no corrompe la organización -------------------------------
@pytest.mark.parametrize("vacio", [None, ""])
def test_convertir_omite_las_respuestas_vacias(repo, admin_repo, url, vacio):
    diagnostico = repo.registrar(_registro()).diagnostico_id
    _ejecutar(url, "UPDATE diagnosticos SET respuestas = respuestas || %s::jsonb", json.dumps({"ctx_dolores": vacio}))
    organizacion = admin_repo.convertir(diagnostico, "admin@ejemplo.co")
    filas = _filas(url, "SELECT valor FROM respuestas_encuesta WHERE organizacion_id = %s AND pregunta_id = 'ctx_dolores'", organizacion)
    assert filas == []
