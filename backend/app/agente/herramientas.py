"""Herramientas de ALIX: esquemas para Claude y su ejecución contra la base de datos."""
import json
from pathlib import Path
from typing import Any, Callable

from app import metodologia
from app.agente import estado as maquina
from app.encuesta.puntuacion import faltantes, puntuar
from app.rutas.criticidad import desde_respuestas
from app.ingesta.markdown import dividir_secciones, estimar_tokens, recortar_a_tokens
from app.medicion.kpis import resumen_valor
from app.portafolio.priorizacion import priorizar

TIPOS_ENTREGABLE = ["hallazgo", "objetivo_negocio", "brecha", "plan_trabajo", "informe_valor"]
TIPOS_INICIATIVA = metodologia.rubrica_priorizacion()["tipos_iniciativa"]
_ESCALA = {"type": "integer", "minimum": 1, "maximum": 5}

ESQUEMAS: list[dict] = [
    {"name": "ver_estado",
     "description": "Fase actual de la organización, entregables que faltan para cerrarla y requerimientos abiertos. Úsala al inicio de cada conversación.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "ver_rutas",
     "description": "Rutas de criticidad de la organización (calculadas desde la encuesta), en orden de trabajo, con el estado de los documentos solicitados y el cupo de carga restante. Úsala para decidir dónde profundizar.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "listar_documentos",
     "description": "Lista los documentos cargados (ya convertidos a Markdown) con su ruta y tokens estimados.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "leer_ficha",
     "description": "Lee la ficha de un documento: metadatos, estructura de secciones y extracto. Es la lectura más barata; úsala antes de buscar o leer secciones.",
     "input_schema": {"type": "object", "properties": {
         "documento": {"type": "string", "description": "Nombre exacto del documento."}},
         "required": ["documento"]}},
    {"name": "leer_seccion",
     "description": "Lee una sección del .md de un documento (por ejemplo 'Pág. 4' u 'Hoja: Ventas'), con tope de tokens.",
     "input_schema": {"type": "object", "properties": {
         "documento": {"type": "string"},
         "seccion": {"type": "string", "description": "Título de la sección tal como aparece en la ficha."}},
         "required": ["documento", "seccion"]}},
    {"name": "pedir_documento",
     "description": "Solicita a la organización un documento adicional para afinar una ruta. Solo si queda cupo de carga y el documento resuelve un vacío concreto.",
     "input_schema": {"type": "object", "properties": {
         "ruta": {"type": "string", "description": "Clave de la ruta (procesos, datos, tecnologia, talento, cultura, cliente, estrategia)."},
         "nombre": {"type": "string"},
         "para_que": {"type": "string", "description": "Qué vacío resuelve y qué propuesta afina."},
         "prioridad": {"type": "integer", "minimum": 1, "maximum": 3}},
         "required": ["ruta", "nombre", "para_que", "prioridad"]}},
    {"name": "buscar_documentos",
     "description": "Búsqueda semántica en los documentos de la organización. Devuelve fragmentos con su fuente (documento y sección) para citarla, dentro del presupuesto de tokens por búsqueda.",
     "input_schema": {"type": "object", "properties": {
         "consulta": {"type": "string", "description": "Qué buscar, en lenguaje natural."},
         "k": {"type": "integer", "minimum": 1, "maximum": 15, "default": 6}},
         "required": ["consulta"]}},
    {"name": "ver_madurez",
     "description": "Resultado de la encuesta de madurez digital: índice global, puntaje por dimensión y respuestas de contexto.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "ver_registros",
     "description": "Consulta entregables ya registrados (hallazgos, brechas, objetivos, planes...).",
     "input_schema": {"type": "object", "properties": {
         "tipo": {"type": "string", "enum": TIPOS_ENTREGABLE + ["priorizacion"]},
         "fase": {"type": "integer"}}}},
    {"name": "registrar_entregable",
     "description": "Guarda un entregable de la fase actual. Siempre con fuente verificable.",
     "input_schema": {"type": "object", "properties": {
         "tipo": {"type": "string", "enum": TIPOS_ENTREGABLE},
         "titulo": {"type": "string"},
         "contenido": {"type": "object", "description": "Detalle estructurado (por ejemplo: dimension, nivel_actual, nivel_objetivo, impacto)."},
         "fuente": {"type": "string", "description": "Documento y ubicación, pregunta de encuesta o 'consultor'."}},
         "required": ["tipo", "titulo", "contenido", "fuente"]}},
    {"name": "pedir_requerimiento",
     "description": "Registra información que falta y que el consultor o la organización deben aportar.",
     "input_schema": {"type": "object", "properties": {
         "pregunta": {"type": "string"},
         "motivo": {"type": "string", "description": "Para qué se necesita."},
         "critico": {"type": "boolean", "description": "True si bloquea el cierre de la fase."}},
         "required": ["pregunta", "motivo", "critico"]}},
    {"name": "proponer_iniciativa",
     "description": "Agrega una iniciativa (automatización, herramienta, datos, IA o formación) al portafolio.",
     "input_schema": {"type": "object", "properties": {
         "titulo": {"type": "string"}, "descripcion": {"type": "string"},
         "tipo": {"type": "string", "enum": TIPOS_INICIATIVA},
         "valor": _ESCALA, "esfuerzo": _ESCALA, "adopcion": _ESCALA, "riesgo": _ESCALA,
         "herramientas": {"type": "array", "items": {"type": "string"}},
         "origen": {"type": "string", "description": "Brecha u objetivo que atiende."}},
         "required": ["titulo", "descripcion", "tipo", "valor", "esfuerzo", "adopcion", "riesgo", "origen"]}},
    {"name": "priorizar_portafolio",
     "description": "Calcula puntaje, cuadrante y ola de todas las iniciativas según la rúbrica JHERZ y guarda la priorización.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "registrar_kpi",
     "description": "Define un KPI con línea base y meta, idealmente ligado a una iniciativa.",
     "input_schema": {"type": "object", "properties": {
         "nombre": {"type": "string"}, "unidad": {"type": "string"},
         "linea_base": {"type": "number"}, "meta": {"type": "number"},
         "frecuencia": {"type": "string", "enum": ["semanal", "quincenal", "mensual", "trimestral"]},
         "iniciativa_id": {"type": "string"}},
         "required": ["nombre", "unidad", "linea_base", "meta", "frecuencia"]}},
    {"name": "registrar_medicion",
     "description": "Registra un valor medido de un KPI.",
     "input_schema": {"type": "object", "properties": {
         "kpi_id": {"type": "string"}, "valor": {"type": "number"}, "nota": {"type": "string"}},
         "required": ["kpi_id", "valor"]}},
    {"name": "ver_valor",
     "description": "Tablero de valor: KPIs, avance hacia la meta y alertas.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "solicitar_cierre_fase",
     "description": "Pide al consultor que apruebe el cierre de la fase actual. Solo cuando los entregables mínimos estén completos.",
     "input_schema": {"type": "object", "properties": {
         "resumen": {"type": "string", "description": "Resumen ejecutivo de lo logrado en la fase."}},
         "required": ["resumen"]}},
]


class Ejecutor:
    """Ejecuta herramientas para una organización. Dependencias inyectables para pruebas."""

    def __init__(self, repo, buscar: Callable, listar_docs: Callable):
        self.repo = repo
        self._buscar = buscar
        self._listar_docs = listar_docs

    @property
    def fase(self) -> int:
        return self.repo.organizacion()["fase_actual"]

    @property
    def politica(self) -> dict:
        """Topes del plan comercial de la organización."""
        return metodologia.politica_carga(self.repo.organizacion().get("plan"))

    def ejecutar(self, nombre: str, entrada: dict) -> str:
        metodo = getattr(self, f"h_{nombre}", None)
        if metodo is None:
            return json.dumps({"error": f"Herramienta desconocida: {nombre}"})
        try:
            return json.dumps(metodo(**entrada), ensure_ascii=False, default=str)
        except Exception as e:                      # el error vuelve a ALIX para que corrija
            return json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False)

    # --- Lectura --------------------------------------------------------------
    def h_ver_estado(self) -> dict[str, Any]:
        fase = self.fase
        est = maquina.evaluar(fase, self.repo.conteos_fase(fase), self.repo.fase_aprobada(fase))
        return {"fase": fase, "nombre": est.nombre, "resumen": est.resumen(),
                "faltantes": est.faltantes, "requerimientos_abiertos": self.repo.requerimientos_abiertos()}

    def h_listar_documentos(self):
        return [{k: d[k] for k in ("nombre", "tipo", "ruta_trabajo", "tokens")} for d in self.repo.documentos_md()]

    def h_ver_rutas(self):
        politica = self.politica
        if politica["plan"] == metodologia.PLAN_PENDIENTE:
            respuestas = self.repo.respuestas()
            if not respuestas or faltantes(respuestas):
                return {"plan": "pendiente", "aviso": "La encuesta aún no está completa."}
            r = desde_respuestas(respuestas)
            return {"plan": "pendiente", "rutas": r["rutas"], "recomendacion_plan": r["recomendacion_plan"],
                    "aviso": "La organización aún no elige plan. Explica el resultado y la recomendación; "
                             "no pidas documentos todavía."}
        cupo = self.repo.estado_cupo()
        return {"plan": politica["plan"], "rutas": self.repo.rutas(), "solicitudes": self.repo.solicitudes(),
                "cupo_restante": politica["carga"]["max_archivos_total"] - cupo.total_cargados}

    def _md(self, documento: str, campo: str) -> str:
        doc = self.repo.documento_md(documento)
        if not doc:
            raise ValueError(f"No existe el documento '{documento}'. Usa listar_documentos.")
        return Path(doc[campo]).read_text(encoding="utf-8")

    def h_leer_ficha(self, documento: str):
        return {"ficha": self._md(documento, "ficha_ruta")}

    def h_leer_seccion(self, documento: str, seccion: str):
        tope = self.politica["analisis"]["max_tokens_por_lectura"]
        secciones = dividir_secciones(self._md(documento, "md_ruta"))
        buscado = seccion.lower().lstrip("# ").strip()
        for titulo, texto in secciones:
            if titulo.lower() == buscado:
                return {"seccion": titulo, "texto": recortar_a_tokens(texto, tope)}
        return {"error": "Sección no encontrada", "disponibles": [t for t, _ in secciones][:40]}

    def h_buscar_documentos(self, consulta: str, k: int = 6):
        tope = self.politica["analisis"]["max_tokens_por_busqueda"]
        salida, usados = [], 0
        for frag in self._buscar(self.repo.org, consulta, k):
            t = estimar_tokens(frag["texto"])
            if usados + t > tope:
                break
            salida.append(frag)
            usados += t
        return {"fragmentos": salida, "tokens_usados": usados, "tope": tope}

    def h_pedir_documento(self, ruta: str, nombre: str, para_que: str, prioridad: int):
        politica = self.politica["carga"]
        pendientes = len(self.repo.solicitudes("pendiente"))
        cargados = self.repo.estado_cupo().total_cargados
        if cargados + pendientes >= politica["max_archivos_total"]:
            return {"ok": False, "motivo": "No queda cupo de carga. Prioriza con las solicitudes pendientes "
                                           "o pide al consultor ampliar el cupo."}
        return {"ok": True, "id": self.repo.agregar_solicitud(ruta, nombre, para_que, prioridad, "alix")}

    def h_ver_madurez(self):
        resp = self.repo.respuestas()
        if not resp:
            return {"aviso": "La organización aún no ha respondido la encuesta."}
        contexto = {k: v for k, v in resp.items() if k.startswith("ctx_")}
        return {"contexto": contexto, **puntuar({k: v for k, v in resp.items() if k not in contexto})}

    def h_ver_registros(self, tipo: str | None = None, fase: int | None = None):
        return self.repo.registros(tipo, fase)

    def h_ver_valor(self):
        return resumen_valor(self.repo.kpis_con_ultima_medicion())

    # --- Escritura ------------------------------------------------------------
    def h_registrar_entregable(self, tipo: str, titulo: str, contenido: dict, fuente: str):
        return {"id": self.repo.registrar(self.fase, tipo, titulo, contenido, fuente)}

    def h_pedir_requerimiento(self, pregunta: str, motivo: str, critico: bool):
        return {"id": self.repo.pedir_requerimiento(self.fase, pregunta, motivo, critico)}

    def h_proponer_iniciativa(self, **ini):
        return {"id": self.repo.crear_iniciativa(ini)}

    def h_priorizar_portafolio(self):
        priorizadas = priorizar(self.repo.iniciativas())
        self.repo.guardar_priorizacion(priorizadas)
        self.repo.registrar(self.fase, "priorizacion", "Priorización del portafolio",
                            {"orden": [i["titulo"] for i in priorizadas]}, "rúbrica de priorización JHERZ")
        return priorizadas

    def h_registrar_kpi(self, **kpi):
        return {"id": self.repo.crear_kpi(kpi)}

    def h_registrar_medicion(self, kpi_id: str, valor: float, nota: str | None = None):
        self.repo.registrar_medicion(kpi_id, valor, nota)
        return {"ok": True}

    def h_solicitar_cierre_fase(self, resumen: str):
        est = maquina.evaluar(self.fase, self.repo.conteos_fase(self.fase))
        if not est.lista_para_cierre:
            return {"ok": False, "motivo": est.resumen()}
        self.repo.registrar(self.fase, "solicitud_cierre", f"Solicitud de cierre fase {self.fase}",
                            {"resumen": resumen}, "ALIX")
        return {"ok": True, "mensaje": "Solicitud enviada. Esperando aprobación del consultor JHERZ."}
