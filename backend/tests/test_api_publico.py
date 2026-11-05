"""T08: encuesta, autorización y registro públicos (spec REQ-2.8, 2.9, 3.1-3.11, 4.1, 5.5; plan §6 y §8).

El repositorio y Turnstile se simulan; contra Postgres real, ver `test_db_publico.py`.
"""
import json
import logging
import uuid
from dataclasses import asdict

import pytest
from fastapi.testclient import TestClient

from app import metodologia
from app.api import publico
from app.config import config
from app.db.repositorio_publico import CAMPOS_INTERNOS, LimiteExcedido, ResultadoRegistro
from app.main import crear_app
from app.seguridad.limite import LimitadorPorIP
from app.seguridad.turnstile import TurnstileNoDisponible

ESCALA = [p["id"] for s in metodologia.encuesta()["secciones"] for p in s["preguntas"] if p["tipo"] == "escala"]
RESPUESTAS = {**{pid: 3 for pid in ESCALA}, "ctx_sector": "otro", "ctx_tamano": "Más de 1000", "ctx_rol": "gerencia",
              "ctx_objetivo": "reducir_costos", "ctx_dolores": [], "ctx_plazo": "0_3"}
CORREO = "ana@empresa.co"
CAMPOS_RESPUESTA = {"diagnostico_id", "indice", "nivel", "nombre_nivel", "dimensiones", "bloqueantes",
                    "mensaje_bloqueantes", "url_agenda"}


class RepoFalso:
    def __init__(self):
        self.registros: list = []
        self.guardados: dict[str, dict] = {}
        self.ganador_de_la_carrera: dict | None = None     # simula otra petición que ganó con la misma clave

    def buscar_por_clave(self, clave: str) -> dict | None:
        return self.guardados.get(clave)

    def registrar(self, registro) -> ResultadoRegistro:
        if self.ganador_de_la_carrera:
            self.guardados[registro.clave] = self.ganador_de_la_carrera
            return ResultadoRegistro(self.ganador_de_la_carrera["id"], False)
        if sum(r.datos.correo == registro.datos.correo for r in self.registros) >= config.alix_max_diagnosticos_correo:
            raise LimiteExcedido("límite")
        resultado = {k: v for k, v in asdict(registro.diagnostico).items() if k not in CAMPOS_INTERNOS}
        fila = {"id": str(uuid.uuid4()), "hash_cuerpo": registro.hash_cuerpo, "resultado": json.loads(json.dumps(resultado))}
        self.guardados[registro.clave] = fila
        self.registros.append(registro)
        return ResultadoRegistro(fila["id"], True)


class TurnstileFalso:
    """Como el real, cada token sirve una sola vez."""
    def __init__(self):
        self.usados: list[str] = []
        self.rechazar = False
        self.caido = False

    def __call__(self, token: str) -> bool:
        if self.caido:
            raise TurnstileNoDisponible("caído")
        if self.rechazar or token in self.usados:
            return False
        self.usados.append(token)
        return True


@pytest.fixture
def repo() -> RepoFalso:
    return RepoFalso()


@pytest.fixture
def turnstile() -> TurnstileFalso:
    return TurnstileFalso()


@pytest.fixture
def limitador() -> LimitadorPorIP:
    return LimitadorPorIP(maximo=1000, ventana_segundos=3600)


@pytest.fixture
def cliente(repo, turnstile, limitador) -> TestClient:
    aplicacion = crear_app(habilitar_consola=False)
    aplicacion.dependency_overrides[publico.obtener_repositorio] = lambda: repo
    aplicacion.dependency_overrides[publico.obtener_verificador] = lambda: turnstile
    aplicacion.dependency_overrides[publico.obtener_limitador] = lambda: limitador
    return TestClient(aplicacion)


def _version() -> str:
    return metodologia.politica_autorizacion()["vigente"]


def _cuerpo(**cambios) -> dict:
    base = {
        "respuestas": dict(RESPUESTAS),
        "registro": {"correo": CORREO, "nombre": "Ana Ruiz", "organizacion": "Empresa SAS", "cargo": "Gerente",
                     "ciudad": "Bogotá", "telefono": None},
        "consentimiento": {"acepta_informe_contacto": True, "acepta_contenido": False, "version_autorizacion": _version()},
        "turnstile_token": "token-1",
        "campo_trampa": "",
    }
    return {**base, **cambios}


def _enviar(cliente: TestClient, cuerpo: dict | None = None, clave: str | None = None, cabeceras: dict | None = None):
    return cliente.post("/publico/diagnosticos", json=_cuerpo() if cuerpo is None else cuerpo,
                        headers={"Idempotency-Key": clave or str(uuid.uuid4()), **(cabeceras or {})})


def _campos_con_error(respuesta) -> list[str]:
    return [e["campo"] for e in respuesta.json()["detail"]["errores"]]


def _mensaje(respuesta) -> str:
    return respuesta.json()["detail"]["errores"][0]["mensaje"]


# --- GET /publico/encuesta ------------------------------------------------------------------
def test_encuesta_sin_ctx_dolor_ni_rutas(cliente):
    respuesta = cliente.get("/publico/encuesta")
    assert respuesta.status_code == 200
    texto = respuesta.text
    assert "ctx_dolor\"" not in texto and "\"rutas\"" not in texto and "\"publica\"" not in texto


def test_encuesta_trae_las_23_preguntas_publicas_y_se_puede_cachear(cliente):
    respuesta = cliente.get("/publico/encuesta")
    assert sum(len(s["preguntas"]) for s in respuesta.json()["secciones"]) == 23
    assert respuesta.headers["cache-control"] == "max-age=300"


# --- GET /publico/autorizacion --------------------------------------------------------------
def test_autorizacion_trae_version_vigente_y_las_dos_finalidades(cliente):
    datos = cliente.get("/publico/autorizacion").json()
    politica = metodologia.politica_autorizacion()
    assert datos["version"] == politica["vigente"]
    assert datos["politica_url"] == politica["politica_url"]
    assert [(f["id"], f["obligatoria"]) for f in datos["finalidades"]] == [("informe", True), ("contenido", False)]
    assert all(f["texto"].strip() for f in datos["finalidades"])


# --- 201 y lista explícita de campos --------------------------------------------------------
def test_registro_valido_responde_201_con_el_resultado(cliente, repo):
    respuesta = _enviar(cliente)
    assert respuesta.status_code == 201
    datos = respuesta.json()
    assert set(datos) == CAMPOS_RESPUESTA
    assert datos["diagnostico_id"] == repo.guardados[next(iter(repo.guardados))]["id"]
    assert datos["indice"] == 50 and datos["nivel"] == 3
    assert len(datos["dimensiones"]) == len(metodologia.rubrica_madurez()["dimensiones"])
    assert set(datos["dimensiones"][0]) == {"dimension", "nombre", "puntaje", "nivel"}


@pytest.mark.parametrize("prohibido", ["lead_score", "peso_correo_verificado", "versiones", "sha256", "casos_uso",
                                       "valor_estimado", "matriz", "recomendacion_plan"])
def test_la_respuesta_no_expone_campos_internos(cliente, prohibido):
    assert prohibido not in _enviar(cliente).text


def test_los_bloqueantes_traen_solo_nombre_y_nivel(cliente):
    respuestas = {**RESPUESTAS, **{pid: 1 for pid in ESCALA}}
    datos = _enviar(cliente, _cuerpo(respuestas=respuestas)).json()
    assert 1 <= len(datos["bloqueantes"]) <= 3
    assert all(set(b) == {"nombre", "nivel"} for b in datos["bloqueantes"])
    assert datos["mensaje_bloqueantes"] is None


def test_sin_bloqueantes_llega_el_mensaje(cliente):
    respuestas = {**RESPUESTAS, **{pid: 5 for pid in ESCALA}}
    datos = _enviar(cliente, _cuerpo(respuestas=respuestas)).json()
    assert datos["bloqueantes"] == []
    assert "sin bloqueantes significativos" in datos["mensaje_bloqueantes"].lower()


def test_url_agenda_viene_de_la_configuracion(cliente, monkeypatch):
    monkeypatch.setattr(config, "alix_url_agenda", "https://agenda.example/sesion")
    assert _enviar(cliente).json()["url_agenda"] == "https://agenda.example/sesion"
    monkeypatch.setattr(config, "alix_url_agenda", "")
    assert _enviar(cliente, _cuerpo(turnstile_token="token-2")).json()["url_agenda"] is None


def test_mismas_respuestas_dan_el_mismo_resultado(cliente):
    a = _enviar(cliente).json()
    b = _enviar(cliente, _cuerpo(turnstile_token="token-2")).json()
    a.pop("diagnostico_id"), b.pop("diagnostico_id")
    assert a == b


def test_el_servidor_recalcula_y_rechaza_un_resultado_del_cliente(cliente, repo):
    respuesta = _enviar(cliente, _cuerpo(resultado={"indice": 100}))
    assert respuesta.status_code == 422
    assert "resultado" in _campos_con_error(respuesta)
    assert repo.registros == []


# --- Consentimiento y evidencia -------------------------------------------------------------
@pytest.mark.parametrize("consentimiento", [
    {"acepta_contenido": False, "version_autorizacion": "x"},
    {"acepta_informe_contacto": False, "acepta_contenido": False, "version_autorizacion": "x"},
    {"acepta_informe_contacto": "true", "acepta_contenido": False, "version_autorizacion": "x"},
    {"acepta_informe_contacto": 1, "acepta_contenido": False, "version_autorizacion": "x"},
])
def test_sin_autorizacion_expresa_responde_422_con_mensaje(cliente, repo, turnstile, consentimiento):
    consentimiento["version_autorizacion"] = _version()
    respuesta = _enviar(cliente, _cuerpo(consentimiento=consentimiento))
    assert respuesta.status_code == 422
    assert "consentimiento.acepta_informe_contacto" in _campos_con_error(respuesta)
    assert "autorización" in _mensaje(respuesta) and "informe" in _mensaje(respuesta)
    assert repo.registros == [] and turnstile.usados == []


def test_sin_bloque_de_consentimiento_explica_por_que_se_necesita(cliente):
    cuerpo = _cuerpo()
    del cuerpo["consentimiento"]
    respuesta = _enviar(cliente, cuerpo)
    assert respuesta.status_code == 422 and "autorización" in _mensaje(respuesta)


def test_version_de_autorizacion_desconocida_responde_422(cliente, repo):
    consentimiento = {"acepta_informe_contacto": True, "acepta_contenido": False, "version_autorizacion": "no-existe"}
    respuesta = _enviar(cliente, _cuerpo(consentimiento=consentimiento))
    assert respuesta.status_code == 422
    assert _campos_con_error(respuesta) == ["consentimiento.version_autorizacion"]
    assert repo.registros == []


@pytest.mark.parametrize("acepta_contenido", [True, False])
def test_el_texto_de_la_autorizacion_lo_resuelve_el_servidor(cliente, repo, acepta_contenido):
    consentimiento = {"acepta_informe_contacto": True, "acepta_contenido": acepta_contenido,
                      "version_autorizacion": _version()}
    assert _enviar(cliente, _cuerpo(consentimiento=consentimiento)).status_code == 201
    textos = metodologia.politica_autorizacion()["versiones"][_version()]["finalidades"]
    guardadas = {a.finalidad: a for a in repo.registros[0].autorizaciones}
    assert guardadas["informe"].texto == textos["informe"]["texto"] and guardadas["informe"].aceptada is True
    assert guardadas["contenido"].texto == textos["contenido"]["texto"]
    assert guardadas["contenido"].aceptada is acepta_contenido
    assert {a.version for a in guardadas.values()} == {_version()}


def test_no_acepta_el_texto_de_la_autorizacion_desde_el_cliente(cliente, repo):
    consentimiento = {"acepta_informe_contacto": True, "acepta_contenido": False, "version_autorizacion": _version(),
                      "texto": "Texto inventado"}
    respuesta = _enviar(cliente, _cuerpo(consentimiento=consentimiento))
    assert respuesta.status_code == 422 and repo.registros == []


# --- Datos de registro ----------------------------------------------------------------------
@pytest.mark.parametrize("correo", ["", "sin-arroba", "a@b", "a b@c.co", "a@b@c.co", "a@b.co\nBcc:x@y.co", "a" * 250 + "@b.co", 7])
def test_correo_invalido_responde_422_junto_al_campo(cliente, repo, turnstile, correo):
    registro = {**_cuerpo()["registro"], "correo": correo}
    respuesta = _enviar(cliente, _cuerpo(registro=registro))
    assert respuesta.status_code == 422
    assert _campos_con_error(respuesta) == ["registro.correo"]
    assert repo.registros == [] and turnstile.usados == []


@pytest.mark.parametrize("campo", ["nombre", "organizacion", "cargo", "ciudad"])
@pytest.mark.parametrize("valor", ["", "   ", "x" * 201, "con\x00nulo", None])
def test_datos_obligatorios_invalidos_responden_422(cliente, campo, valor):
    registro = {**_cuerpo()["registro"], campo: valor}
    respuesta = _enviar(cliente, _cuerpo(registro=registro))
    assert respuesta.status_code == 422 and _campos_con_error(respuesta) == [f"registro.{campo}"]


def test_el_telefono_es_opcional_y_se_limpian_los_espacios(cliente, repo):
    registro = {"correo": f"  {CORREO} ", "nombre": " Ana ", "organizacion": "E", "cargo": "G", "ciudad": "B"}
    assert _enviar(cliente, _cuerpo(registro=registro)).status_code == 201
    datos = repo.registros[0].datos
    assert (datos.correo, datos.nombre, datos.telefono) == (CORREO, "Ana", None)


@pytest.mark.parametrize("telefono", ["1" * 31, "con\x00nulo", 3001234567])
def test_telefono_invalido_se_reporta_con_el_nombre_del_campo(cliente, telefono):
    registro = {**_cuerpo()["registro"], "telefono": telefono}
    respuesta = _enviar(cliente, _cuerpo(registro=registro))
    assert respuesta.status_code == 422
    assert set(_campos_con_error(respuesta)) == {"registro.telefono"}


def test_los_errores_no_devuelven_lo_que_escribio_la_persona(cliente):
    registro = {**_cuerpo()["registro"], "correo": "secreto-sin-arroba"}
    assert "secreto-sin-arroba" not in _enviar(cliente, _cuerpo(registro=registro)).text


def test_un_caracter_invalido_en_unicode_no_rompe_el_servidor(cliente):
    crudo = json.dumps(_cuerpo()).replace("Ana Ruiz", "\\ud800")
    respuesta = cliente.post("/publico/diagnosticos", content=crudo, headers={"Idempotency-Key": str(uuid.uuid4())})
    assert respuesta.status_code == 422 and _campos_con_error(respuesta) == ["registro.nombre"]


# --- Respuestas de la encuesta --------------------------------------------------------------
def test_ctx_dolor_en_el_envio_responde_422(cliente, repo):
    respuesta = _enviar(cliente, _cuerpo(respuestas={**RESPUESTAS, "ctx_dolor": "Mucho papel"}))
    assert respuesta.status_code == 422
    assert _campos_con_error(respuesta) == ["respuestas.ctx_dolor"]
    assert repo.registros == []


@pytest.mark.parametrize("cambio, campo", [
    ({"ctx_sector": "inexistente"}, "ctx_sector"),
    ({"est_1": 6}, "est_1"),
    ({"est_1": True}, "est_1"),
    ({"pregunta_rara": 1}, "pregunta_rara"),
    ({"ctx_dolores": ["reportes", "documental", "agendamiento", "talento_nomina"]}, "ctx_dolores"),
])
def test_respuesta_invalida_responde_422_con_el_campo(cliente, cambio, campo):
    respuesta = _enviar(cliente, _cuerpo(respuestas={**RESPUESTAS, **cambio}))
    assert respuesta.status_code == 422 and _campos_con_error(respuesta) == [f"respuestas.{campo}"]


def test_pregunta_obligatoria_faltante_responde_422(cliente):
    respuestas = {k: v for k, v in RESPUESTAS.items() if k != "ctx_plazo"}
    respuesta = _enviar(cliente, _cuerpo(respuestas=respuestas))
    assert respuesta.status_code == 422 and _campos_con_error(respuesta) == ["respuestas.ctx_plazo"]


def test_ctx_dolores_es_opcional(cliente):
    respuestas = {k: v for k, v in RESPUESTAS.items() if k != "ctx_dolores"}
    assert _enviar(cliente, _cuerpo(respuestas=respuestas)).status_code == 201


# --- Anti-bot -------------------------------------------------------------------------------
def test_campo_trampa_lleno_se_rechaza_sin_gastar_token_ni_nombrar_el_campo(cliente, repo, turnstile):
    respuesta = _enviar(cliente, _cuerpo(campo_trampa="http://spam.example"))
    assert respuesta.status_code == 422
    assert "trampa" not in respuesta.text
    assert repo.registros == [] and turnstile.usados == []


def test_turnstile_invalido_responde_422_y_no_guarda(cliente, repo, turnstile):
    turnstile.rechazar = True
    respuesta = _enviar(cliente)
    assert respuesta.status_code == 422 and _campos_con_error(respuesta) == ["turnstile_token"]
    assert repo.registros == []


def test_turnstile_caido_responde_503_y_no_deja_pasar(cliente, repo, turnstile):
    turnstile.caido = True
    assert _enviar(cliente).status_code == 503
    assert repo.registros == []


def test_sin_token_de_turnstile_responde_422(cliente):
    cuerpo = _cuerpo()
    del cuerpo["turnstile_token"]
    respuesta = _enviar(cliente, cuerpo)
    assert respuesta.status_code == 422 and _campos_con_error(respuesta) == ["turnstile_token"]


# --- Idempotencia ---------------------------------------------------------------------------
def test_dos_envios_iguales_dan_un_diagnostico_y_el_segundo_no_gasta_token(cliente, repo, turnstile):
    clave = str(uuid.uuid4())
    primero = _enviar(cliente, clave=clave)
    segundo = _enviar(cliente, clave=clave)
    assert (primero.status_code, segundo.status_code) == (201, 409)
    assert segundo.json() == primero.json()
    assert len(repo.registros) == 1 and turnstile.usados == ["token-1"]


def test_el_hash_ignora_el_token_de_turnstile_y_el_orden_de_los_campos(cliente, repo):
    clave = str(uuid.uuid4())
    assert _enviar(cliente, clave=clave).status_code == 201
    invertido = dict(reversed(list(_cuerpo(turnstile_token="token-nuevo").items())))
    assert _enviar(cliente, invertido, clave=clave).status_code == 409
    assert len(repo.registros) == 1


def test_misma_clave_con_otro_cuerpo_responde_422(cliente, repo):
    clave = str(uuid.uuid4())
    assert _enviar(cliente, clave=clave).status_code == 201
    registro = {**_cuerpo()["registro"], "correo": "otra@empresa.co"}
    respuesta = _enviar(cliente, _cuerpo(registro=registro), clave=clave)
    assert respuesta.status_code == 422 and _campos_con_error(respuesta) == ["Idempotency-Key"]
    assert len(repo.registros) == 1


def test_la_clave_se_compara_sin_importar_mayusculas(cliente, repo):
    clave = str(uuid.uuid4())
    assert _enviar(cliente, clave=clave).status_code == 201
    assert _enviar(cliente, clave=clave.upper()).status_code == 409


@pytest.mark.parametrize("cabeceras", [{}, {"Idempotency-Key": "no-es-uuid"}])
def test_sin_clave_valida_responde_422(cliente, repo, cabeceras):
    respuesta = cliente.post("/publico/diagnosticos", json=_cuerpo(), headers=cabeceras)
    assert respuesta.status_code == 422 and _campos_con_error(respuesta) == ["Idempotency-Key"]
    assert repo.registros == []


@pytest.mark.parametrize("igual, codigo", [(True, 409), (False, 422)])
def test_si_otra_peticion_gana_la_carrera_se_compara_el_hash(cliente, repo, igual, codigo):
    resultado = {"indice": 1, "nivel": 1, "nombre_nivel": "Inicial", "dimensiones": [], "bloqueantes": [],
                 "mensaje_bloqueantes": "m"}
    huella = publico.hash_cuerpo(_cuerpo()) if igual else "otro"
    repo.ganador_de_la_carrera = {"id": str(uuid.uuid4()), "hash_cuerpo": huella, "resultado": resultado}
    assert _enviar(cliente).status_code == codigo


# --- Límites --------------------------------------------------------------------------------
def test_cuarto_diagnostico_del_correo_responde_429(cliente):
    for numero in range(3):
        assert _enviar(cliente, _cuerpo(turnstile_token=f"token-{numero}")).status_code == 201
    respuesta = _enviar(cliente, _cuerpo(turnstile_token="token-3"))
    assert respuesta.status_code == 429 and _campos_con_error(respuesta) == ["registro.correo"]


def test_la_ip_excedida_responde_429_con_retry_after(cliente, limitador):
    limitador.maximo = 1
    cabeceras = {"X-Forwarded-For": "203.0.113.7"}
    assert _enviar(cliente, cabeceras=cabeceras).status_code == 201
    respuesta = _enviar(cliente, _cuerpo(turnstile_token="token-2"), cabeceras=cabeceras)
    assert respuesta.status_code == 429
    assert int(respuesta.headers["retry-after"]) > 0


def test_el_limite_por_ip_va_antes_de_validar_el_cuerpo(cliente, limitador):
    limitador.maximo = 0
    respuesta = cliente.post("/publico/diagnosticos", content=b"no es json", headers={"X-Forwarded-For": "203.0.113.7"})
    assert respuesta.status_code == 429


def test_cambiar_los_valores_a_la_izquierda_no_evade_el_limite(cliente, limitador):
    limitador.maximo = 1
    assert _enviar(cliente, cabeceras={"X-Forwarded-For": "1.1.1.1, 203.0.113.7"}).status_code == 201
    falsa = _enviar(cliente, _cuerpo(turnstile_token="t2"), cabeceras={"X-Forwarded-For": "8.8.8.8, 203.0.113.7"})
    assert falsa.status_code == 429


def test_otra_ip_real_tiene_su_propio_contador(cliente, limitador):
    limitador.maximo = 1
    assert _enviar(cliente, cabeceras={"X-Forwarded-For": "203.0.113.7"}).status_code == 201
    otra = _enviar(cliente, _cuerpo(turnstile_token="t2"), cabeceras={"X-Forwarded-For": "203.0.113.8"})
    assert otra.status_code == 201


def test_cabeceras_duplicadas_no_evaden_el_limite(cliente, limitador):
    """El proxy agrega al final: leer solo la primera cabecera dejaría elegir la IP al atacante."""
    limitador.maximo = 1
    clave = {"Idempotency-Key": str(uuid.uuid4())}
    primera = cliente.post("/publico/diagnosticos", content=json.dumps(_cuerpo()),
                           headers=[("X-Forwarded-For", "1.1.1.1"), ("X-Forwarded-For", "203.0.113.7"), *clave.items()])
    assert primera.status_code == 201
    clave = {"Idempotency-Key": str(uuid.uuid4())}
    segunda = cliente.post("/publico/diagnosticos", content=json.dumps(_cuerpo(turnstile_token="t2")),
                           headers=[("X-Forwarded-For", "8.8.8.8"), ("X-Forwarded-For", "203.0.113.7"), *clave.items()])
    assert segunda.status_code == 429


def test_la_posicion_de_la_ip_se_configura(cliente, limitador, monkeypatch):
    """Con dos saltos (real, proxy) el último valor es el proxy: no debe unir a todos en un contador."""
    monkeypatch.setattr(config, "alix_ip_saltos_proxy", 2)
    limitador.maximo = 1
    assert _enviar(cliente, cabeceras={"X-Forwarded-For": "203.0.113.7, 10.0.0.1"}).status_code == 201
    otra = _enviar(cliente, _cuerpo(turnstile_token="t2"), cabeceras={"X-Forwarded-For": "203.0.113.8, 10.0.0.1"})
    assert otra.status_code == 201
    repetida = _enviar(cliente, _cuerpo(turnstile_token="t3"), cabeceras={"X-Forwarded-For": "9.9.9.9, 203.0.113.7, 10.0.0.1"})
    assert repetida.status_code == 429


# --- Cuerpo ---------------------------------------------------------------------------------
@pytest.mark.parametrize("crudo", [b"no es json", b"[1, 2]", b"\xff\xfe", b"[" * 60000])
def test_cuerpo_que_no_es_un_objeto_json_responde_422(cliente, crudo):
    respuesta = cliente.post("/publico/diagnosticos", content=crudo, headers={"Idempotency-Key": str(uuid.uuid4())})
    assert respuesta.status_code == 422 and _campos_con_error(respuesta) == ["cuerpo"]


def test_cuerpo_demasiado_grande_responde_413(cliente):
    respuesta = cliente.post("/publico/diagnosticos", content=b" " * 70_000, headers={"Idempotency-Key": str(uuid.uuid4())})
    assert respuesta.status_code == 413


# --- Datos personales -----------------------------------------------------------------------
def test_ningun_dato_personal_llega_a_los_logs(cliente, caplog, turnstile):
    with caplog.at_level(logging.DEBUG):
        _enviar(cliente)
        registro = {**_cuerpo()["registro"], "correo": "invalido-ana"}
        _enviar(cliente, _cuerpo(registro=registro))
        turnstile.caido = True
        _enviar(cliente, _cuerpo(turnstile_token="t2"))
    for dato in (CORREO, "invalido-ana", "Ana Ruiz", "Empresa SAS", "token-1", "t2"):
        assert dato not in caplog.text


# --- Superficie -----------------------------------------------------------------------------
def test_en_produccion_las_rutas_nuevas_responden_con_la_consola_apagada(cliente):
    assert cliente.get("/publico/encuesta").status_code == 200
    assert cliente.get("/publico/autorizacion").status_code == 200
    assert cliente.get("/encuesta").status_code == 404
