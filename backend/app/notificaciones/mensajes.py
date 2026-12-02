"""Contenido de los correos: informe al prospecto (REQ-5.1) y avisos al administrador (REQ-7.2, 5.4).

Plantillas Jinja2 con autoescape: nombre y organización los escribe el prospecto.
Cada correo al prospecto lleva el canal de derechos del titular (REQ-8.1).
"""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app import metodologia
from app.config import config
from app.notificaciones.correo import Correo
from app.rutas.criticidad import desde_respuestas

PLANTILLAS = Path(__file__).parent / "plantillas"
ASUNTO_INFORME = "Tu diagnóstico de madurez digital · JHERZ.TECH"
ASUNTO_RECORDATORIO = "¿Revisamos juntos tu diagnóstico? · JHERZ.TECH"
NOMBRE_PDF = "diagnostico-madurez-digital-jherz.pdf"
MOTIVOS = {"registro": "Nuevo diagnóstico registrado",
           "informe_no_entregado": "No se pudo entregar el informe"}


def _plantilla(nombre: str):
    entorno = Environment(loader=FileSystemLoader(PLANTILLAS), autoescape=select_autoescape(["html", "j2"]))
    return entorno.get_template(nombre)


def _url_agenda(diagnostico_id) -> str | None:
    return f"{config.alix_url_agenda}?metadata[diagnostico_id]={diagnostico_id}" if config.alix_url_agenda else None


def _url_politica() -> str:
    c = metodologia.consentimiento()
    return c["versiones"][c["vigente"]]["url_politica"]


def informe(datos: dict, pdf: bytes) -> Correo:
    """`datos`: fila de RepositorioPublico.datos_diagnostico (diagnóstico + prospecto)."""
    r = datos["resultado"]
    contexto = {"nombre": datos["nombre"], "indice": r["indice"], "nombre_nivel": r["nombre_nivel"],
                "rutas": [b["nombre"] for b in r["bloqueantes"]], "url_agenda": _url_agenda(datos["id"]),
                "url_politica": _url_politica(), "correo_derechos": config.alix_correo_derechos}
    texto = (f"Hola {datos['nombre']}:\n\nAdjuntamos el informe de tu diagnóstico de madurez digital. "
             f"Índice: {r['indice']}/100 (nivel {r['nombre_nivel']}).\n\n"
             + (f"Agenda tu sesión de devolución: {contexto['url_agenda']}\n\n" if contexto["url_agenda"] else "")
             + f"Para consultar, actualizar o suprimir tus datos escribe a {config.alix_correo_derechos} "
               f"o consulta {contexto['url_politica']}.\n\nJHERZ.TECH")
    return Correo(para=datos["correo"], asunto=ASUNTO_INFORME,
                  html=_plantilla("correo_informe.html.j2").render(**contexto), texto=texto,
                  adjuntos=[(NOMBRE_PDF, pdf)])


def aviso_admin(datos: dict, motivo: str = "registro") -> Correo:
    """REQ-7.2: nombre, organización, sector, índice, lead score, plan de ALIX recomendado y agenda."""
    recomendado = desde_respuestas(datos["respuestas"])["recomendacion_plan"]["recomendado"]
    filas = [("Nombre", datos["nombre"]), ("Organización", datos["organizacion"]), ("Cargo", datos["cargo"]),
             ("Ciudad", datos["ciudad"]), ("Sector", datos["sector"]),
             ("Índice", f"{datos['indice']}/100 · {datos['resultado']['nombre_nivel']}"),
             ("Lead score", str(datos["lead_score"])),
             ("Plan de ALIX recomendado", metodologia.planes()[recomendado]["nombre"]),
             ("Estado de agenda", datos["estado_agenda"]), ("Estado del informe", datos["estado_informe"]),
             ("Diagnóstico", str(datos["id"]))]
    titulo = MOTIVOS.get(motivo, motivo)
    texto = titulo + "\n\n" + "\n".join(f"{k}: {v}" for k, v in filas)
    return Correo(para=config.admin_correo, asunto=f"[ALIX] {titulo}: {datos['organizacion']}",
                  html=_plantilla("correo_admin.html.j2").render(titulo=titulo, filas=filas), texto=texto)


def recordatorio(datos: dict) -> Correo:
    """REQ-6.3: único recordatorio para agendar la sesión de devolución."""
    r = datos["resultado"]
    contexto = {"nombre": datos["nombre"], "indice": r["indice"], "nombre_nivel": r["nombre_nivel"],
                "url_agenda": _url_agenda(datos["id"]) or "https://jherz.tech",
                "url_politica": _url_politica(), "correo_derechos": config.alix_correo_derechos}
    texto = (f"Hola {datos['nombre']}:\n\nHace unos días completaste el diagnóstico (índice {r['indice']}/100). "
             f"En una sesión de 30 minutos, sin costo, convertimos esos resultados en un plan.\n\n"
             f"Agenda aquí: {contexto['url_agenda']}\n\nEste es el único recordatorio que te enviaremos.\n\n"
             f"Para consultar, actualizar o suprimir tus datos escribe a {config.alix_correo_derechos} "
             f"o consulta {contexto['url_politica']}.\n\nJHERZ.TECH")
    return Correo(para=datos["correo"], asunto=ASUNTO_RECORDATORIO,
                  html=_plantilla("correo_recordatorio.html.j2").render(**contexto), texto=texto)
