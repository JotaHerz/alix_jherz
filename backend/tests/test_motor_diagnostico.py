"""T03: motor del diagnóstico público (índice, nivel, fortalezas, bloqueantes, versiones)."""
import json
import os
import random
import subprocess
import sys
from dataclasses import asdict
from fractions import Fraction
from math import floor
from pathlib import Path

import pytest
import yaml

from app import metodologia
from app.diagnostico.motor import ErrorValidacion, diagnosticar, indice_100
from app.diagnostico.versiones import ARCHIVOS, VERSION_MOTOR, version_archivo, versiones

RAIZ = Path(__file__).parents[2]
CASO = yaml.safe_load((RAIZ / "evals/casos/empresa_ficticia_01.yaml").read_text(encoding="utf-8"))
ESCALA = [p["id"] for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "escala"]
INFORME = metodologia.catalogo_informe()


def _respuestas(valor: int = 3, **cambios) -> dict:
    return {**{pid: valor for pid in ESCALA}, "ctx_sector": "otro", "ctx_tamano": "21-250", "ctx_rol": "gerencia",
            "ctx_objetivo": "reducir_costos", "ctx_dolores": [], "ctx_plazo": "sin_definir", **cambios}


def _ids(items: list[dict], campo: str = "dimension") -> list[str]:
    return [i[campo] for i in items]


# --- Casos de referencia ----------------------------------------------------------------
def test_todo_1_es_indice_0_e_inicial():
    d = diagnosticar(_respuestas(1))
    assert (d.indice, d.nivel, d.nombre_nivel) == (0, 1, "Inicial")
    assert len(d.bloqueantes) == 3 and d.mensaje_bloqueantes is None


def test_todo_5_es_100_optimizado_sin_bloqueantes():
    d = diagnosticar(_respuestas(5))
    assert (d.indice, d.nivel, d.nombre_nivel) == (100, 5, "Optimizado")
    assert d.bloqueantes == []
    assert "sin bloqueantes significativos" in d.mensaje_bloqueantes.lower()


def test_borde_2_98_es_49_y_nivel_2_con_respuestas_reales():
    # est = 3,5; seis dimensiones en 3; ia = (2+2+3)/3 = 2,33. Suma 23,83 / 8 = 2,97875 → g = 2,98
    # índice = (298 − 100) // 4 = 49; nivel = int(2,98) = 2
    d = diagnosticar(_respuestas(3, est_1=4, ia_1=2, ia_2=2))
    assert d.indice_global == 2.98
    assert (d.indice, d.nivel, d.nombre_nivel) == (49, 2, "Exploratorio")


def test_mixto_ia_en_4_y_resto_en_2():
    # (7 × 2 + 4) / 8 = 2,25 → índice (225 − 100) // 4 = 31, nivel 2
    d = diagnosticar(_respuestas(2, ia_1=4, ia_2=4, ia_3=4))
    assert (d.indice_global, d.indice, d.nivel, d.nombre_nivel) == (2.25, 31, 2, "Exploratorio")
    assert _ids(d.fortalezas) == ["ia_gobierno", "estrategia"]
    # procesos es relevante por reducir_costos: 0,75 × 1,5 → 100 (tope). El resto en 2 da 75.
    assert _ids(d.bloqueantes, "ruta") == ["procesos", "estrategia", "datos"]
    assert [b["criticidad"] for b in d.bloqueantes] == [100, 75, 75]


def test_empresa_ficticia_01_migrada_a_v3():
    # Dimensiones: est 2; pro 1,5; dat 1,5; tec 2; tal 2; cul 2,5; cli 2; ia 1,33.
    # Suma 14,83 / 8 = 1,85375 → g = 1,85; índice (185 − 100) // 4 = 21; nivel 1.
    d = diagnosticar(CASO["encuesta"])
    assert (d.indice_global, d.indice, d.nivel, d.nombre_nivel) == (1.85, 21, 1, "Inicial")
    assert _ids(d.fortalezas) == ["cultura", "estrategia"]         # 2,5 y luego el primer 2,0 de la rúbrica
    # Relevantes: procesos y cliente por pedidos_ventas; datos porque ctx_dolor dice "Excel". Las tres topan en 100
    # y empatan: primero el menor puntaje (1,5; 1,5; 2,0). La cuarta sería ia_gobierno, 0,9175 × 100 = 92.
    assert [(b["ruta"], b["criticidad"]) for b in d.bloqueantes] == [("procesos", 100), ("datos", 100), ("cliente", 100)]
    assert [(r["ruta"], r["criticidad"]) for r in d.rutas][3] == ("ia_gobierno", 92)
    assert sum(r["nivel"] == "critica" for r in d.rutas) == 7       # solo cultura queda en alta: 0,625 → 62
    assert d.recomendacion_plan["recomendado"] == "profesional"


def test_caso_migrado_solo_usa_ids_de_la_encuesta_v3():
    enc = CASO["encuesta"]
    assert enc["ctx_objetivo"] == "reducir_costos"
    assert enc["ctx_dolores"] == ["pedidos_ventas"]
    assert isinstance(enc["ctx_plazo"], str)      # sin comillas, YAML leería 3_6 como el entero 36


# --- Índice y nivel ---------------------------------------------------------------------
@pytest.mark.parametrize("centesimas", range(100, 501))
def test_indice_equivale_a_floor_exacto(centesimas):
    exacto = floor(Fraction(centesimas - 100, 400) * 100)
    assert indice_100(centesimas / 100) == exacto


@pytest.mark.parametrize("centesimas", range(100, 501))
def test_indice_y_nivel_siempre_coinciden_en_el_tramo(centesimas):
    g = centesimas / 100
    assert min(indice_100(g) // 25 + 1, 5) == int(g)


def test_g_1_2_da_5_no_4():
    assert indice_100(1.2) == 5


# --- Fortalezas y brechas (REQ-5.1b) ----------------------------------------------------
def test_fortalezas_son_las_2_mas_altas():
    d = diagnosticar(_respuestas(2, dat_1=5, dat_2=5, cul_1=4, cul_2=4))
    assert _ids(d.fortalezas) == ["datos", "cultura"]
    assert [f["puntaje"] for f in d.fortalezas] == [5.0, 4.0]


def test_empates_de_fortalezas_siguen_el_orden_de_la_rubrica():
    assert _ids(diagnosticar(_respuestas(3)).fortalezas) == ["estrategia", "procesos"]


def test_orden_no_depende_del_orden_de_las_respuestas():
    base = _respuestas(2, dat_1=5, cul_2=4)
    claves = list(base)
    random.Random(7).shuffle(claves)
    assert asdict(diagnosticar({k: base[k] for k in claves})) == asdict(diagnosticar(base))


def test_brechas_traen_todas_las_dimensiones_con_puntaje_y_nivel():
    d = diagnosticar(_respuestas(2, dat_1=5, dat_2=4))
    assert len(d.brechas) == 8
    assert d.brechas[-1] == {"dimension": "datos", "nombre": "Datos y analítica", "puntaje": 4.5, "nivel": 4}
    assert [b["puntaje"] for b in d.brechas] == sorted(b["puntaje"] for b in d.brechas)


def test_dimensiones_para_el_radar_siguen_el_orden_de_la_rubrica():
    d = diagnosticar(_respuestas(2, dat_1=5))
    assert _ids(d.dimensiones) == list(metodologia.rubrica_madurez()["dimensiones"])


# --- Bloqueantes (REQ-4.1, 5.1c) --------------------------------------------------------
def test_criticidad_media_es_bloqueante_y_baja_no():
    media = diagnosticar(_respuestas(5, est_1=4, est_2=4))        # brecha 0,25 → 25: media
    assert [(b["ruta"], b["nivel"]) for b in media.bloqueantes] == [("estrategia", "media")]
    assert media.mensaje_bloqueantes is None
    baja = diagnosticar(_respuestas(5, est_1=4))                  # brecha 0,125 → 12: baja
    assert baja.bloqueantes == [] and baja.mensaje_bloqueantes


def test_bloqueantes_traen_explicacion_del_catalogo():
    for b in diagnosticar(_respuestas(1)).bloqueantes:
        assert b["explicacion"] == INFORME["bloqueantes"]["explicaciones"][b["ruta"]]
        assert set(b) == {"ruta", "nombre", "nivel", "criticidad", "explicacion"}


def test_sector_no_cambia_los_bloqueantes():
    a = diagnosticar(_respuestas(2, ctx_sector="manufactura"))
    b = diagnosticar(_respuestas(2, ctx_sector="salud"))
    assert a.bloqueantes == b.bloqueantes


# --- Catálogo del informe ---------------------------------------------------------------
def test_cada_ruta_tiene_explicacion_y_no_sobran():
    assert set(INFORME["bloqueantes"]["explicaciones"]) == set(metodologia.rutas()["rutas"])


def test_nivel_minimo_de_bloqueante_existe_en_las_rutas():
    assert INFORME["bloqueantes"]["nivel_minimo"] in metodologia.rutas()["niveles"]


def test_hoja_de_ruta_por_cada_nivel_con_30_60_90():
    assert set(INFORME["hoja_de_ruta"]) == set(metodologia.rubrica_madurez()["niveles"])
    for pasos in INFORME["hoja_de_ruta"].values():
        assert set(pasos) == {30, 60, 90} and all(pasos.values())


def test_checklist_cubre_los_4_riesgos_de_req_5_1g():
    assert {r["id"] for r in INFORME["checklist_riesgos"]} == {
        "datos_personales", "ia_no_controlada", "proveedores", "supervision_humana"}


# --- Determinismo (REQ-5.5) -------------------------------------------------------------
def _json(respuestas: dict) -> str:
    return json.dumps(asdict(diagnosticar(respuestas)), sort_keys=True, ensure_ascii=False)


def test_dos_corridas_producen_el_mismo_json():
    assert _json(CASO["encuesta"]) == _json(CASO["encuesta"])


def test_mismo_json_entre_procesos_con_distinta_semilla_de_hash():
    programa = ("import json, sys, yaml; from dataclasses import asdict; from app.diagnostico.motor import diagnosticar;"
                "r = yaml.safe_load(open(sys.argv[1], encoding='utf-8'))['encuesta'];"
                "sys.stdout.buffer.write(json.dumps(asdict(diagnosticar(r)), sort_keys=True).encode())")
    salidas = {subprocess.run([sys.executable, "-c", programa, str(RAIZ / "evals/casos/empresa_ficticia_01.yaml")],
                              cwd=RAIZ / "backend", env={**os.environ, "PYTHONHASHSEED": semilla},
                              capture_output=True, check=True).stdout
               for semilla in ("1", "2")}
    assert len(salidas) == 1


def test_no_altera_las_respuestas_recibidas():
    respuestas = _respuestas(2, ctx_dolores=["reportes"])
    copia = json.loads(json.dumps(respuestas))
    diagnosticar(respuestas)
    assert respuestas == copia


# --- Versiones (REQ-5.6) ----------------------------------------------------------------
def test_diagnostico_registra_las_versiones():
    assert diagnosticar(_respuestas()).versiones == versiones()


def test_versiones_traen_version_y_hash_de_los_archivos_existentes():
    salida = versiones()
    assert salida.pop("motor") == VERSION_MOTOR
    assert set(salida) == {clave for clave, ruta in ARCHIVOS.items() if ruta.exists()}
    assert {"encuesta", "madurez", "priorizacion", "rutas", "carga", "casos_uso", "informe"} <= set(salida)
    for entrada in salida.values():
        assert set(entrada) == {"version", "sha256"} and len(entrada["sha256"]) == 12
    assert salida["encuesta"]["version"] == 4 and salida["madurez"]["version"] == 2


def test_hash_cambia_con_el_contenido(tmp_path):
    ruta = tmp_path / "a.yaml"
    ruta.write_bytes(b"version: 1\nx: 1\n")
    antes = version_archivo(ruta)
    ruta.write_bytes(b"version: 1\nx: 2\n")
    despues = version_archivo(ruta)
    assert antes["version"] == despues["version"] and antes["sha256"] != despues["sha256"]


def test_hash_no_depende_del_fin_de_linea(tmp_path):
    # git con autocrlf deja CRLF en Windows y Docker lee LF: la versión debe ser la misma.
    lf, crlf = tmp_path / "lf.yaml", tmp_path / "crlf.yaml"
    lf.write_bytes(b"version: 1\nx: 1\n")
    crlf.write_bytes(b"version: 1\r\nx: 1\r\n")
    assert version_archivo(lf) == version_archivo(crlf)


def test_archivo_sin_version_es_un_error(tmp_path):
    ruta = tmp_path / "a.yaml"
    ruta.write_text("x: 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="version"):
        version_archivo(ruta)


# --- Validación ------------------------------------------------------------------------
@pytest.mark.parametrize("campo, valor, motivo", [
    ("est_1", 0, "escala"), ("est_1", 6, "escala"), ("est_1", 3.5, "escala"), ("est_1", True, "escala"),
    ("est_1", "abc", "escala"), ("est_1", "3", "escala"),
    ("ctx_sector", "inexistente", "opcion"), ("ctx_sector", ["salud"], "opcion"), ("ctx_sector", {"a": 1}, "opcion"),
    ("ctx_objetivo", "Reducir errores en pedidos", "opcion"),
    ("ctx_dolores", ["inexistente"], "opcion"), ("ctx_dolores", "reportes", "opcion"), ("ctx_dolores", [{"a": 1}], "opcion"),
    ("ctx_dolores", ["reportes", "documental", "agendamiento", "inventario_compras"], "maximo"),
    ("ctx_dolores", ["reportes", "reportes"], "repetida"),
    ("ctx_dolor", "x" * 281, "longitud"), ("ctx_dolor", 5, "texto"),
    ("no_existe", 3, "desconocida"),
])
def test_respuesta_invalida_indica_campo_y_motivo(campo, valor, motivo):
    with pytest.raises(ErrorValidacion) as error:
        diagnosticar(_respuestas(**{campo: valor}))
    assert (error.value.campo, error.value.motivo) == (campo, motivo)


@pytest.mark.parametrize("campo", ["est_1", "ctx_sector", "ctx_plazo", "ia_3"])
def test_obligatoria_ausente_o_vacia_es_error(campo):
    sin_campo = _respuestas()
    del sin_campo[campo]
    for respuestas in (sin_campo, _respuestas(**{campo: ""}), _respuestas(**{campo: None})):
        with pytest.raises(ErrorValidacion) as error:
            diagnosticar(respuestas)
        assert (error.value.campo, error.value.motivo) == (campo, "faltante")


def test_opcionales_pueden_faltar():
    respuestas = _respuestas()
    del respuestas["ctx_dolores"]
    assert diagnosticar(respuestas).indice == 50


@pytest.mark.parametrize("cambios", [
    {"ctx_dolores": ["reportes", "documental", "agendamiento"]}, {"ctx_dolor": "x" * 280}, {"ctx_dolor": ""},
])
def test_valores_limite_validos(cambios):
    assert diagnosticar(_respuestas(**cambios)).indice == 50
