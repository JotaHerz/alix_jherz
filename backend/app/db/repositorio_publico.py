"""Acceso a datos del diagnóstico público (spec REQ-3.4, 3.9, 3.10, 5.6; plan §8).

No filtra por organización porque un prospecto aún no es cliente (ADR-003). Ningún dato personal sale de estas tablas
hacia `trabajos`, logs o excepciones.
"""
from dataclasses import asdict, dataclass
from datetime import datetime

import psycopg
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.config import config
from app.diagnostico.lead_score import lead_score_actual
from app.diagnostico.motor import Diagnostico
from app.notificaciones.correo import MOTIVO_NO_ENTREGADO, DatosEnvio, DatosSolicitud
from app.seguridad.enlaces import VIGENCIA_CONFIRMACION_DIAS

CAMPOS_INTERNOS = ("lead_score_inicial", "peso_correo_verificado")
TRABAJOS_DEL_REGISTRO = ("enviar_informe", "notificar_admin")
MINUTOS_RESERVA = 10
DIAS_PARA_RECORDATORIO = 3          # REQ-6.3
MAX_SOLICITUDES_CORREO_DIA = 3      # [SUPUESTO] para que nadie inunde un buzón ajeno con confirmaciones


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
        self._registrar_evento(con, "registro_completado")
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

    # --- Embudo (REQ-9.1) ---------------------------------------------------------------------------
    def _registrar_evento(self, con: psycopg.Connection, tipo: str, sesion: str | None = None, seccion: str | None = None) -> None:
        """Los que escribe el servidor no llevan sesión ni diagnóstico: el embudo cuenta, no sigue a nadie."""
        con.execute("INSERT INTO eventos_embudo (tipo, sesion, seccion) VALUES (%s, %s, %s)", (tipo, sesion, seccion))

    def registrar_evento(self, tipo: str, sesion: str, seccion: str | None) -> None:
        with self._conexion() as con:
            self._registrar_evento(con, tipo, sesion, seccion)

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
                "NOT EXISTS (SELECT 1 FROM diagnosticos o WHERE o.prospecto_id = d.prospecto_id AND o.creado > d.creado) AS mas_reciente, "
                "EXISTS (SELECT 1 FROM solicitudes_titular s WHERE s.correo = p.correo AND s.tipo = 'supresion' "
                " AND s.estado = 'pendiente' AND s.confirmada IS NOT NULL) AS supresion_pendiente "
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
            mas_reciente=fila["mas_reciente"], supresion_pendiente=fila["supresion_pendiente"])

    def marcar_enviado(self, trabajo: dict, referencia: str) -> None:
        with self._conexion() as con:
            # El envío va fuera de la transacción: si entretanto se suprimió al titular, su id en el proveedor no se guarda.
            con.execute("UPDATE trabajos t SET estado = 'enviado', enviado = now(), reservado_hasta = NULL, proveedor_ref = CASE WHEN "
                        "EXISTS (SELECT 1 FROM diagnosticos d WHERE d.id::text = t.payload->>'diagnostico_id' AND d.prospecto_id IS NOT NULL) "
                        "OR EXISTS (SELECT 1 FROM solicitudes_titular s WHERE s.id::text = t.payload->>'solicitud_id' AND s.correo IS NOT NULL) "
                        "THEN %s::text END WHERE t.id = %s", (referencia, trabajo["id"]))
            if trabajo["tipo"] == "enviar_informe":      # solo desde pendiente: el rebote pudo llegar primero
                cambio = con.execute("UPDATE diagnosticos SET estado_informe = 'enviado' WHERE id = %s AND estado_informe = 'pendiente' "
                                     "RETURNING id", (trabajo["payload"]["diagnostico_id"],)).fetchone()
                if cambio:
                    self._registrar_evento(con, "informe_entregado")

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

    # --- Agenda (REQ-6.1-6.4) ---------------------------------------------------------------------------
    def confirmar_agenda(self, diagnostico_id: str) -> bool:
        """"Confirmar y agendar": prueba el buzón, así que verifica. Agendar de verdad lo avisa el webhook. False: ya no hay titular."""
        with self._conexion() as con:
            titular = con.execute("SELECT p.id FROM prospectos p JOIN diagnosticos d ON d.prospecto_id = p.id "
                                  "WHERE d.id = %s FOR UPDATE OF p", (diagnostico_id,)).fetchone()
            if titular is None:
                return False
            self._marcar_verificado(con, titular["id"])
            return True

    def _guardar_cita(self, con: psycopg.Connection, diagnostico_id, uid: str, inicio) -> None:
        """Un webhook repetido o tardío no duplica la cita ni revive una que ya cambió de estado."""
        con.execute("INSERT INTO citas (diagnostico_id, proveedor_ref, inicio, estado) VALUES (%s, %s, %s, 'confirmada') "
                    "ON CONFLICT (proveedor_ref) DO NOTHING", (diagnostico_id, uid, inicio))
        cambio = con.execute("UPDATE diagnosticos SET estado_agenda = 'agendada' WHERE id = %s AND estado_agenda <> 'agendada' "
                             "AND EXISTS (SELECT 1 FROM citas c WHERE c.diagnostico_id = %s AND c.estado = 'confirmada') RETURNING id",
                             (diagnostico_id, diagnostico_id)).fetchone()
        if cambio and not con.execute("SELECT 1 FROM citas WHERE diagnostico_id = %s AND estado <> 'confirmada'",
                                      (diagnostico_id,)).fetchone():
            self._registrar_evento(con, "sesion_agendada")   # una sesión reprogramada o retomada no cuenta otra vez

    def _bloquear_diagnostico_vigente(self, con: psycopg.Connection, diagnostico_id: str | None) -> dict | None:
        """Sin titular (suprimido) no se guarda nada: la cita ya no tendría a quién mostrarse."""
        if diagnostico_id is None:
            return None
        return con.execute("SELECT id FROM diagnosticos WHERE id = %s AND prospecto_id IS NOT NULL FOR UPDATE",
                           (diagnostico_id,)).fetchone()

    def registrar_cita(self, diagnostico_id: str, uid: str, inicio) -> None:
        with self._conexion() as con:
            if self._bloquear_diagnostico_vigente(con, diagnostico_id):
                self._guardar_cita(con, diagnostico_id, uid, inicio)

    def reprogramar_cita(self, diagnostico_id: str | None, uid: str, uid_anterior: str | None, inicio) -> None:
        """Si el webhook no trae los metadatos, el diagnóstico se ubica por la cita anterior."""
        with self._conexion() as con:
            anterior = con.execute("SELECT diagnostico_id FROM citas WHERE proveedor_ref = %s", (uid_anterior,)).fetchone()
            destino = diagnostico_id or (str(anterior["diagnostico_id"]) if anterior else None)
            if not self._bloquear_diagnostico_vigente(con, destino):
                return
            con.execute("UPDATE citas SET estado = 'reprogramada' WHERE proveedor_ref = %s", (uid_anterior,))
            self._guardar_cita(con, destino, uid, inicio)

    def cancelar_cita(self, uid: str) -> None:
        with self._conexion() as con:
            cita = con.execute("UPDATE citas SET estado = 'cancelada' WHERE proveedor_ref = %s RETURNING diagnostico_id", (uid,)).fetchone()
            if cita is None:
                return
            con.execute("UPDATE diagnosticos SET estado_agenda = 'sin_agendar' WHERE id = %s AND NOT EXISTS "
                        "(SELECT 1 FROM citas c WHERE c.diagnostico_id = %s AND c.estado = 'confirmada')",
                        (cita["diagnostico_id"], cita["diagnostico_id"]))

    def encolar_recordatorios(self, ahora: datetime) -> int:
        """Un único recordatorio por titular (REQ-6.3), del diagnóstico más reciente: es el único cuyo informe recibió."""
        with self._conexion() as con:
            return con.execute(
                "INSERT INTO trabajos (tipo, payload) "
                "SELECT 'recordatorio', jsonb_build_object('diagnostico_id', d.id::text) "
                "FROM diagnosticos d JOIN prospectos p ON p.id = d.prospecto_id "
                "WHERE d.estado_agenda = 'sin_agendar' AND d.estado_informe = 'enviado' AND p.envios_detenidos IS NULL "
                "AND d.creado <= %s - make_interval(days => %s) "
                "AND NOT EXISTS (SELECT 1 FROM diagnosticos o WHERE o.prospecto_id = p.id AND o.creado > d.creado) "
                "AND NOT EXISTS (SELECT 1 FROM diagnosticos o WHERE o.prospecto_id = p.id AND o.estado_agenda = 'agendada') "
                "AND NOT EXISTS (SELECT 1 FROM trabajos t JOIN diagnosticos o ON o.id::text = t.payload->>'diagnostico_id' "
                "                WHERE t.tipo = 'recordatorio' AND o.prospecto_id = p.id)",
                (ahora, DIAS_PARA_RECORDATORIO)).rowcount

    # --- Derechos del titular y suscripción (REQ-3.5, 8.1) -------------------------------------------
    def _encolar_solicitud(self, con: psycopg.Connection, tipo: str, solicitud_id) -> None:
        con.execute("INSERT INTO trabajos (tipo, payload) VALUES (%s, %s)", (tipo, Jsonb({"solicitud_id": str(solicitud_id)})))

    def crear_solicitud(self, correo: str, tipo: str, detalle: str | None) -> None:
        """No devuelve nada a propósito: quien llama no debe poder distinguir si el correo existe.

        Con un correo desconocido no se guarda nada ni se escribe a ese buzón: no hay datos sobre los cuales responder.
        """
        with self._conexion() as con:
            prospecto = con.execute("SELECT id FROM prospectos WHERE correo = %s FOR UPDATE", (correo,)).fetchone()
            if prospecto is None:
                return
            recientes = con.execute("SELECT count(*) AS n FROM solicitudes_titular WHERE correo = %s "
                                    "AND creado > now() - interval '24 hours'", (correo,)).fetchone()["n"]
            if recientes >= MAX_SOLICITUDES_CORREO_DIA:
                return
            solicitud = con.execute("INSERT INTO solicitudes_titular (correo, tipo, detalle) VALUES (%s, %s, %s) RETURNING id",
                                    (correo, tipo, detalle)).fetchone()
            self._encolar_solicitud(con, "confirmar_derechos", solicitud["id"])

    def purgar_solicitudes_sin_confirmar(self, ahora: datetime) -> int:
        """Sin confirmar, el enlace ya venció y nadie las puede atender: el correo y el texto libre no tienen por qué quedarse.

        Nunca se verificó el buzón, así que lo escrito pudo ser de un tercero. Un día de margen sobre la vigencia del enlace.
        """
        vencidas = "FROM solicitudes_titular WHERE confirmada IS NULL AND creado < %s - make_interval(days => %s)"
        parametros = (ahora, VIGENCIA_CONFIRMACION_DIAS + 1)
        with self._conexion() as con:
            # Sin la fila, una supresión posterior ya no encontraría el id del correo de confirmación en el proveedor.
            con.execute(f"UPDATE trabajos SET proveedor_ref = NULL WHERE payload->>'solicitud_id' IN (SELECT id::text {vencidas})", parametros)
            return con.execute(f"DELETE {vencidas}", parametros).rowcount

    def datos_solicitud(self, solicitud_id: str) -> DatosSolicitud | None:
        with self._conexion() as con:
            fila = con.execute(
                "SELECT s.id, s.correo, s.tipo, s.detalle, s.creado, "
                "(SELECT d.id FROM diagnosticos d JOIN prospectos p ON p.id = d.prospecto_id WHERE p.correo = s.correo "
                " ORDER BY d.creado DESC LIMIT 1) AS diagnostico_id "
                "FROM solicitudes_titular s WHERE s.id = %s", (solicitud_id,)).fetchone()
        if fila is None:
            return None
        return DatosSolicitud(solicitud_id=str(fila["id"]), correo=fila["correo"], tipo=fila["tipo"], detalle=fila["detalle"],
                              creado=fila["creado"], diagnostico_id=str(fila["diagnostico_id"]) if fila["diagnostico_id"] else None)

    def confirmar_solicitud(self, solicitud_id: str) -> None:
        """Solo la primera vez y solo si sigue viva. Una supresión detiene los envíos mientras se resuelve (REQ-8.1)."""
        with self._conexion() as con:
            fila = con.execute("UPDATE solicitudes_titular SET confirmada = now() "
                               "WHERE id = %s AND confirmada IS NULL AND correo IS NOT NULL RETURNING id, tipo, correo",
                               (solicitud_id,)).fetchone()
            if fila is None:
                return
            if fila["tipo"] == "supresion":
                con.execute("UPDATE prospectos SET envios_detenidos = COALESCE(envios_detenidos, now()) WHERE correo = %s",
                            (fila["correo"],))
            self._encolar_solicitud(con, "notificar_derechos", fila["id"])

    def solicitar_supresion_por_enlace(self, diagnostico_id: str) -> None:
        """"No lo solicité / eliminar mis datos": el enlace del correo ya prueba el buzón, así que nace confirmada."""
        with self._conexion() as con:
            prospecto = con.execute("SELECT p.id, p.correo FROM prospectos p JOIN diagnosticos d ON d.prospecto_id = p.id "
                                    "WHERE d.id = %s FOR UPDATE OF p", (diagnostico_id,)).fetchone()
            if prospecto is None:
                return
            con.execute("UPDATE prospectos SET envios_detenidos = COALESCE(envios_detenidos, now()) WHERE id = %s", (prospecto["id"],))
            abierta = con.execute("SELECT 1 FROM solicitudes_titular WHERE correo = %s AND tipo = 'supresion' "
                                  "AND estado = 'pendiente' AND confirmada IS NOT NULL", (prospecto["correo"],)).fetchone()
            if abierta:
                return
            solicitud = con.execute("INSERT INTO solicitudes_titular (correo, tipo, confirmada) VALUES (%s, 'supresion', now()) RETURNING id",
                                    (prospecto["correo"],)).fetchone()
            self._encolar_solicitud(con, "notificar_derechos", solicitud["id"])

    def _marcar_verificado(self, con: psycopg.Connection, prospecto_id) -> None:
        """Parte de lo guardado en cada diagnóstico: repetir no acumula y un YAML nuevo no cambia el resultado (plan §5)."""
        con.execute("UPDATE prospectos SET correo_verificado = COALESCE(correo_verificado, now()) WHERE id = %s", (prospecto_id,))
        con.execute("UPDATE diagnosticos SET lead_score = lead_score_inicial + peso_correo_verificado WHERE prospecto_id = %s",
                    (prospecto_id,))

    def confirmar_contenido(self, diagnostico_id: str) -> bool:
        """Segundo paso del doble opt-in. False si no eligió la finalidad 2, si detuvo los envíos o si ya no hay titular."""
        with self._conexion() as con:
            prospecto = con.execute(
                "SELECT p.id, p.envios_detenidos, "
                "(SELECT a.aceptada FROM autorizaciones a WHERE a.prospecto_id = p.id AND a.finalidad = 'contenido' "
                " ORDER BY a.fecha DESC LIMIT 1) AS acepta "
                "FROM prospectos p JOIN diagnosticos d ON d.prospecto_id = p.id WHERE d.id = %s FOR UPDATE OF p",
                (diagnostico_id,)).fetchone()
            if prospecto is None or not prospecto["acepta"] or prospecto["envios_detenidos"]:
                return False
            con.execute("UPDATE prospectos SET contenido_confirmado = COALESCE(contenido_confirmado, now()) WHERE id = %s",
                        (prospecto["id"],))
            self._marcar_verificado(con, prospecto["id"])
            return True

    def p95_informe_segundos(self) -> float | None:
        """NFR: informe en menos de 5 minutos en el p95 (enviado − creado)."""
        with self._conexion() as con:
            fila = con.execute("SELECT percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM enviado - creado)) AS p "
                               "FROM trabajos WHERE tipo = 'enviar_informe' AND enviado IS NOT NULL").fetchone()
        return None if fila["p"] is None else float(fila["p"])
