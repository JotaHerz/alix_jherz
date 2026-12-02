"""Consola de ALIX por organización (`/organizaciones/...`, `/encuesta`, `/planes`).

Sin autenticación todavía: solo se monta con ALIX_HABILITAR_CONSOLA=true (desarrollo).
En producción queda apagada hasta la feature 002 (spec 001, C8; ADR-003).
"""
import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile
from pydantic import BaseModel

from app import metodologia
from app.agente import estado as maquina
from app.agente.alix import conversar
from app.db.repositorio import Repositorio, crear_organizacion
from app.encuesta.puntuacion import faltantes, puntuar
from app.medicion.kpis import resumen_valor
from app.rutas.criticidad import desde_respuestas, plan_documental

router = APIRouter(tags=["consola"])


class NuevaOrganizacion(BaseModel):
    nombre: str
    sector: str | None = None        # el plan NO se elige aquí: se elige después de la encuesta


class EleccionPlan(BaseModel):
    plan: str                        # esencial | profesional | empresarial (ver politicas/carga.yaml)
    elegido_por: str | None = None


class RespuestasEncuesta(BaseModel):
    respuestas: dict[str, str | int]
    respondido_por: str | None = None


class Mensaje(BaseModel):
    mensaje: str


class Aprobacion(BaseModel):
    aprobado_por: str
    comentario: str | None = None


@router.get("/planes")
def ver_planes():
    return {clave: {**info, "topes": {k: metodologia.politica_carga(clave)[k]
                                      for k in ("carga", "analisis", "cupo_por_nivel")}}
            for clave, info in metodologia.planes().items()}


@router.post("/organizaciones")
def nueva_organizacion(datos: NuevaOrganizacion):
    return {"id": crear_organizacion(datos.nombre, datos.sector), "plan": metodologia.PLAN_PENDIENTE,
            "siguiente_paso": "Responder la encuesta de madurez (GET /encuesta)."}


def _encuesta_completa(repo: Repositorio) -> dict:
    respuestas = repo.respuestas()
    if not respuestas or faltantes(respuestas):
        raise HTTPException(409, "Primero se debe completar la encuesta de madurez; "
                                 "con su resultado se recomienda el plan.")
    return respuestas


@router.get("/organizaciones/{org_id}/recomendacion-plan")
def ver_recomendacion(org_id: str):
    return desde_respuestas(_encuesta_completa(Repositorio(org_id)))["recomendacion_plan"]


@router.put("/organizaciones/{org_id}/plan")
def elegir_plan(org_id: str, datos: EleccionPlan):
    """Elige (o cambia) el plan DESPUÉS de la encuesta y genera el plan documental con sus cupos."""
    repo = Repositorio(org_id)
    resultado = desde_respuestas(_encuesta_completa(repo))
    if datos.plan not in metodologia.planes():
        raise HTTPException(400, f"Plan desconocido: {datos.plan}. Disponibles: {', '.join(metodologia.planes())}")
    anterior = repo.organizacion()["plan"]
    repo.cambiar_plan(datos.plan)
    rutas = resultado["rutas"]
    solicitudes = plan_documental(rutas, repo.politica())
    repo.guardar_rutas(rutas, solicitudes)
    repo.registrar(2, "eleccion_plan", f"Plan elegido: {datos.plan}",
                   {"anterior": anterior, "recomendado": resultado["recomendacion_plan"]["recomendado"]},
                   datos.elegido_por or "consultor")
    return {"plan": datos.plan, "recomendado": resultado["recomendacion_plan"]["recomendado"],
            "rutas": rutas, "documentos_solicitados": solicitudes}


@router.post("/organizaciones/{org_id}/documentos")
async def cargar_documento(org_id: str, archivo: UploadFile, solicitud_id: str | None = None,
                           cargado_por: str | None = None):
    from app.ingesta.cuotas import CargaRechazada
    from app.ingesta.indexador import indexar        # importa embeddings solo cuando se usa
    nombre = Path(archivo.filename or "documento").name
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / nombre
        ruta.write_bytes(await archivo.read())
        try:
            return indexar(org_id, ruta, nombre, cargado_por, solicitud_id)
        except CargaRechazada as e:
            raise HTTPException(422, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))


@router.get("/encuesta")
def ver_encuesta():
    return metodologia.encuesta()


@router.post("/organizaciones/{org_id}/encuesta")
def responder_encuesta(org_id: str, datos: RespuestasEncuesta):
    repo = Repositorio(org_id)
    repo.guardar_respuestas(datos.respuestas, datos.respondido_por)
    todas = repo.respuestas()
    pendientes = faltantes(todas)
    if pendientes:
        contexto = {k: v for k, v in todas.items() if k.startswith("ctx_")}
        return {**puntuar({k: v for k, v in todas.items() if k not in contexto}), "pendientes": pendientes}

    # Encuesta completa → rutas de criticidad + recomendación de plan.
    resultado = desde_respuestas(todas)
    plan_actual = repo.organizacion()["plan"]
    if plan_actual:
        # Ya tenía plan (encuesta repetida): se recalcula el plan documental con ese plan.
        solicitudes = plan_documental(resultado["rutas"], repo.politica())
        repo.guardar_rutas(resultado["rutas"], solicitudes)
    else:
        repo.guardar_rutas(resultado["rutas"], [])      # sin plan aún: no se piden documentos
    if not repo.registros("encuesta_completa"):
        repo.registrar(2, "encuesta_completa", "Encuesta de madurez completa",
                       {"indice_global": resultado["puntuacion"]["indice_global"]}, "encuesta")
    return {**resultado["puntuacion"], "pendientes": [], "rutas": resultado["rutas"],
            "recomendacion_plan": resultado["recomendacion_plan"],
            "plan": plan_actual or metodologia.PLAN_PENDIENTE,
            "siguiente_paso": None if plan_actual else
            "Elegir el plan (PUT /organizaciones/{id}/plan) para generar las solicitudes de documentos."}


@router.get("/organizaciones/{org_id}/plan-documental")
def ver_plan_documental(org_id: str):
    repo = Repositorio(org_id)
    politica = repo.politica()
    cupo = repo.estado_cupo()
    return {"plan": politica["plan"], "rutas": repo.rutas(), "solicitudes": repo.solicitudes(),
            "documentos": repo.documentos_md(),
            "cupo": {"maximo": politica["carga"]["max_archivos_total"], "cargados": cupo.total_cargados,
                     "restante": politica["carga"]["max_archivos_total"] - cupo.total_cargados}}


@router.get("/organizaciones/{org_id}/consumo")
def ver_consumo(org_id: str):
    repo = Repositorio(org_id)
    politica = repo.politica()
    usado, tope = repo.consumo_mes(), politica["analisis"]["max_tokens_mes"]
    return {"plan": politica["plan"], "tokens_mes": usado, "tope_mes": tope,
            "porcentaje": round(usado / tope * 100, 1)}


@router.post("/organizaciones/{org_id}/conversar")
def hablar_con_alix(org_id: str, datos: Mensaje):
    return conversar(org_id, datos.mensaje)


@router.get("/organizaciones/{org_id}/estado")
def estado(org_id: str):
    repo = Repositorio(org_id)
    fase = repo.organizacion()["fase_actual"]
    est = maquina.evaluar(fase, repo.conteos_fase(fase), repo.fase_aprobada(fase))
    return {"fase": fase, "nombre": est.nombre, "resumen": est.resumen(), "faltantes": est.faltantes,
            "requerimientos_abiertos": repo.requerimientos_abiertos()}


@router.post("/organizaciones/{org_id}/fases/{fase}/aprobar")
def aprobar(org_id: str, fase: int, datos: Aprobacion):
    repo = Repositorio(org_id)
    if repo.organizacion()["fase_actual"] != fase:
        raise HTTPException(409, "Solo se puede aprobar la fase actual.")
    est = maquina.evaluar(fase, repo.conteos_fase(fase))
    if not est.lista_para_cierre:
        raise HTTPException(409, est.resumen())
    siguiente = maquina.siguiente_fase(fase)
    repo.aprobar_fase(fase, datos.aprobado_por, datos.comentario, siguiente)
    return {"aprobada": fase, "fase_actual": siguiente or fase}


@router.get("/organizaciones/{org_id}/valor")
def valor(org_id: str):
    return resumen_valor(Repositorio(org_id).kpis_con_ultima_medicion())
