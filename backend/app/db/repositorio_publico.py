"""Acceso a datos del diagnóstico público (spec REQ-3.4, 3.9, 3.10, 5.6; plan §8).

No filtra por organización porque un prospecto aún no es cliente (ADR-003). Ningún dato personal sale de estas tablas
hacia `trabajos`, logs o excepciones.
"""
from dataclasses import asdict, dataclass

import psycopg
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.config import config
from app.diagnostico.lead_score import lead_score_actual
from app.diagnostico.motor import Diagnostico
from app.notificaciones.correo import MOTIVO_NO_ENTREGADO, DatosEnvio

CAMPOS_INTERNOS = ("lead_score_inicial", "peso_correo_verificado")
TRABAJOS_DEL_REGISTRO = ("enviar_informe", "notificar_admin")
MINUTOS_RESERVA = 10


class LimiteExcedido(Exception):
    """El correo ya tiene el máximo de diagnósticos en la ventana. No lleva el correo en el mensaje."""


@dataclass(frozen=True)
class DatosRegistro:
    correo: str
    nombre: str
    organizacion: str
    cargo: str
    ciudad: str
    telefono: str | None = None


@dataclass(frozen=True)
class Autorizacion:
    finalidad: str
    version: str
    texto: str               # resuelto en el servidor, nunca recibido del cliente (REQ-3.4)
    aceptada: bool


@dataclass(frozen=True)
class NuevoRegistro:
    clave: str
    hash_cuerpo: str
    datos: DatosRegistro
    respuestas: dict
    diagnostico: Diagnostico
    autorizaciones: list[Autorizacion]


@dataclass(frozen=True)
class ResultadoRegistro:
    diagnostico_id: str
    creado: bool             # False: esa clave ya existía y no se guardó nada nuevo


def _resultado_publico(diagnostico: Diagnostico) -> dict:
    return {k: v for k, v in asdict(diagnostico).items() if k not in CAMPOS_INTERNOS}


class RepositorioPublico:
    def __init__(self, url: str | None = None):
        self.url = url or config.database_url

    def _conexion(self) -> psycopg.Connection:
        return psycopg.connect(self.url, row_factory=dict_row)

    def buscar_por_clave(self, clave: str) -> dict | None:
        with self._conexion() as con:
            return con.execute("SELECT id, hash_cuerpo, resultado FROM diagnosticos WHERE clave_idempotencia = %s",
                               (clave,)).fetchone()

    def registrar(self, registro: NuevoRegistro) -> ResultadoRegistro:
        """Todo o nada. Lanza LimiteExcedido si el correo ya llegó al tope."""
        try:
            with self._conexion() as con:
                return self._registrar(con, registro)
        except UniqueViolation:
            # Otra petición con la misma clave ganó la carrera, con otro correo: ya no bloquea la misma fila.
            existente = self.buscar_por_clave(registro.clave)
            if existente is None:
                raise
            return ResultadoRegistro(str(existente["id"]), False)

    def _registrar(self, con: psycopg.Connection, registro: NuevoRegistro) -> ResultadoRegistro:
        prospecto = self._bloquear_prospecto(con, registro.datos.correo)
        existente = con.execute("SELECT id FROM diagnosticos WHERE clave_idempotencia = %s", (registro.clave,)).fetchone()
        if existente:
            con.rollback()       # con otro correo, el prospecto recién insertado no tiene autorización: no se guarda
            return ResultadoRegistro(str(existente["id"]), False)
        self._comprobar_limite(con, prospecto["id"])
        self._guardar_autorizaciones(con, prospecto["id"], registro.autorizaciones)
        diagnostico_id = self._guardar_diagnostico(con, prospecto, registro)
        self._guardar_snapshot(con, diagnostico_id, registro.datos)
        self._encolar(con, diagnostico_id)
        return ResultadoRegistro(diagnostico_id, True)

    def _bloquear_prospecto(self, con: psycopg.Connection, correo: str) -> dict:
        """El bloqueo serializa los registros de un mismo correo: sin él, el límite se podría superar."""
        con.execute("INSERT INTO prospectos (correo) VALUES (%s) ON CONFLICT (correo) DO NOTHING", (correo,))
        return con.execute("SELECT id, correo_verificado FROM prospectos WHERE correo = %s FOR UPDATE",
                           (correo,)).fetchone()

    def _comprobar_limite(self, con: psycopg.Connection, prospecto_id) -> None:
        fila = con.execute("SELECT count(*) AS n FROM diagnosticos WHERE prospecto_id = %s "
                           "AND creado > now() - make_interval(hours => %s)",
                           (prospecto_id, config.alix_ventana_diagnosticos_horas)).fetchone()
        if fila["n"] >= config.alix_max_diagnosticos_correo:
            raise LimiteExcedido("El correo alcanzó el máximo de diagnósticos en la ventana.")

    def _guardar_autorizaciones(self, con: psycopg.Connection, prospecto_id, autorizaciones: list[Autorizacion]) -> None:
        for a in autorizaciones:
            con.execute("INSERT INTO autorizaciones (prospecto_id, finalidad, version_autorizacion, texto_mostrado, aceptada) "
                        "VALUES (%s, %s, %s, %s, %s)", (prospecto_id, a.finalidad, a.version, a.texto, a.aceptada))

    def _guardar_diagnostico(self, con: psycopg.Connection, prospecto: dict, registro: NuevoRegistro) -> str:
        d = registro.diagnostico
        actual = lead_score_actual(d.lead_score_inicial, d.peso_correo_verificado, bool(prospecto["correo_verificado"]))
        fila = con.execute(
            "INSERT INTO diagnosticos (prospecto_id, clave_idempotencia, hash_cuerpo, respuestas, resultado, indice, nivel, "
            "sector, lead_score_inicial, lead_score, peso_correo_verificado, versiones) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (prospecto["id"], registro.clave, registro.hash_cuerpo, Jsonb(registro.respuestas),
             Jsonb(_resultado_publico(d)), d.indice, d.nivel, registro.respuestas["ctx_sector"],
             d.lead_score_inicial, actual, d.peso_correo_verificado, Jsonb(d.versiones))).fetchone()
        return str(fila["id"])

    def _guardar_snapshot(self, con: psycopg.Connection, diagnostico_id: str, datos: DatosRegistro) -> None:
        con.execute("INSERT INTO registros_diagnostico (diagnostico_id, nombre, organizacion, cargo, ciudad, telefono) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (diagnostico_id, datos.nombre, datos.organizacion, datos.cargo, datos.ciudad, datos.telefono))

    def _encolar(self, con: psycopg.Connection, diagnostico_id: str) -> None:
        for tipo in TRABAJOS_DEL_REGISTRO:
            con.execute("INSERT INTO trabajos (tipo, payload) VALUES (%s, %s)",
                        (tipo, Jsonb({"diagnostico_id": diagnostico_id})))

    # --- Cola de envíos (plan §8) ---------------------------------------------------------------
    def reservar_trabajo(self) -> dict | None:
        """Transacción corta: al salir no queda ningún bloqueo. El PDF y el envío van fuera."""
        with self._conexion() as con:
            return con.execute(
                "WITH siguiente AS (SELECT id FROM trabajos WHERE estado = 'pendiente' AND proximo_intento <= now() "
                "AND (reservado_hasta IS NULL OR reservado_hasta < now()) "
                "ORDER BY proximo_intento, id FOR UPDATE SKIP LOCKED LIMIT 1) "
                "UPDATE trabajos t SET reservado_hasta = now() + make_interval(mins => %s) FROM siguiente "
                "WHERE t.id = siguiente.id RETURNING t.id, t.tipo, t.payload, t.intentos",
                (MINUTOS_RESERVA,)).fetchone()

    def datos_envio(self, diagnostico_id: str) -> DatosEnvio | None:
        with self._conexion() as con:
            fila = con.execute(
                "SELECT d.id, d.resultado, d.indice, d.sector, d.lead_score_inicial, d.estado_agenda, d.creado, p.correo, "
                "p.contenido_confirmado, p.envios_detenidos, r.nombre, r.organizacion, r.cargo, r.ciudad, r.telefono, "
                "(SELECT a.aceptada FROM autorizaciones a WHERE a.prospecto_id = p.id AND a.finalidad = 'contenido' "
                " ORDER BY a.fecha DESC LIMIT 1) AS acepta_contenido, "
                "NOT EXISTS (SELECT 1 FROM diagnosticos o WHERE o.prospecto_id = d.prospecto_id AND o.creado > d.creado) AS mas_reciente "
                "FROM diagnosticos d LEFT JOIN prospectos p ON p.id = d.prospecto_id "
                "LEFT JOIN registros_diagnostico r ON r.diagnostico_id = d.id WHERE d.id = %s", (diagnostico_id,)).fetchone()
        if fila is None:
            return None
        return DatosEnvio(
            diagnostico_id=str(fila["id"]), correo=fila["correo"], nombre=fila["nombre"], organizacion=fila["organizacion"],
            cargo=fila["cargo"], ciudad=fila["ciudad"], telefono=fila["telefono"], sector=fila["sector"], indice=fila["indice"],
            lead_score_inicial=fila["lead_score_inicial"], estado_agenda=fila["estado_agenda"], creado=fila["creado"],
            resultado=fila["resultado"], acepta_contenido=bool(fila["acepta_contenido"]),
            contenido_confirmado=fila["contenido_confirmado"] is not None, envios_detenidos=fila["envios_detenidos"] is not None,
            mas_reciente=fila["mas_reciente"])

    def marcar_enviado(self, trabajo: dict, referencia: str) -> None:
        with self._conexion() as con:
            con.execute("UPDATE trabajos SET estado = 'enviado', enviado = now(), proveedor_ref = %s, reservado_hasta = NULL "
                        "WHERE id = %s", (referencia, trabajo["id"]))
            if trabajo["tipo"] == "enviar_informe":      # solo desde pendiente: el rebote pudo llegar primero
                con.execute("UPDATE diagnosticos SET estado_informe = 'enviado' WHERE id = %s AND estado_informe = 'pendiente'",
                            (trabajo["payload"]["diagnostico_id"],))

    def marcar_omitido(self, trabajo_id: int) -> None:
        with self._conexion() as con:
            con.execute("UPDATE trabajos SET estado = 'omitido', reservado_hasta = NULL WHERE id = %s", (trabajo_id,))

    def marcar_reemplazado(self, diagnostico_id: str) -> None:
        with self._conexion() as con:
            con.execute("UPDATE diagnosticos SET estado_informe = 'reemplazado' WHERE id = %s AND estado_informe = 'pendiente'",
                        (diagnostico_id,))

    def reprogramar_trabajo(self, trabajo_id: int, intentos: int, codigo: str, minutos: int) -> None:
        with self._conexion() as con:
            con.execute("UPDATE trabajos SET intentos = %s, ultimo_error = %s, reservado_hasta = NULL, "
                        "proximo_intento = now() + make_interval(mins => %s) WHERE id = %s",
                        (intentos, codigo, minutos, trabajo_id))

    def dar_por_fallido(self, trabajo: dict, intentos: int, codigo: str) -> None:
        with self._conexion() as con:
            con.execute("UPDATE trabajos SET estado = 'fallido', intentos = %s, ultimo_error = %s, reservado_hasta = NULL WHERE id = %s",
                        (intentos, codigo, trabajo["id"]))
            if trabajo["tipo"] == "enviar_informe":
                self._marcar_no_entregado(con, trabajo["payload"]["diagnostico_id"])

    def marcar_rebote(self, diagnostico_id: str) -> None:
        with self._conexion() as con:
            self._marcar_no_entregado(con, diagnostico_id)

    def _marcar_no_entregado(self, con: psycopg.Connection, diagnostico_id: str) -> None:
        """Avisa solo si el estado cambió: los webhooks se repiten y el aviso no debe duplicarse."""
        cambio = con.execute("UPDATE diagnosticos SET estado_informe = 'no_entregado' "
                             "WHERE id = %s AND estado_informe <> 'no_entregado' RETURNING id", (diagnostico_id,)).fetchone()
        if cambio:
            con.execute("INSERT INTO trabajos (tipo, payload) VALUES ('notificar_admin', %s)",
                        (Jsonb({"diagnostico_id": diagnostico_id, "motivo": MOTIVO_NO_ENTREGADO}),))

    def detener_envios(self, diagnostico_id: str) -> None:
        """Conserva la primera fecha. No verifica el correo ni toca el lead score (REQ-6.4)."""
        with self._conexion() as con:
            con.execute("UPDATE prospectos SET envios_detenidos = COALESCE(envios_detenidos, now()) "
                        "WHERE id = (SELECT prospecto_id FROM diagnosticos WHERE id = %s)", (diagnostico_id,))

    def p95_informe_segundos(self) -> float | None:
        """NFR: informe en menos de 5 minutos en el p95 (enviado − creado)."""
        with self._conexion() as con:
            fila = con.execute("SELECT percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM enviado - creado)) AS p "
                               "FROM trabajos WHERE tipo = 'enviar_informe' AND enviado IS NOT NULL").fetchone()
        return None if fila["p"] is None else float(fila["p"])
