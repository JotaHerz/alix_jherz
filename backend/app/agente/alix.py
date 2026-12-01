"""Bucle del agente ALIX: Claude + metodología + herramientas, por organización."""
from pathlib import Path

import anthropic

from app import metodologia
from app.agente.herramientas import ESQUEMAS, Ejecutor
from app.config import config
from app.db.repositorio import Repositorio
from app.rag import recuperador

PROMPT_BASE = (Path(__file__).parent / "prompt_sistema.md").read_text(encoding="utf-8")


def _sistema(repo: Repositorio) -> list[dict]:
    org = repo.organizacion()
    fase = metodologia.fase(org["fase_actual"])
    return [
        # Bloque fijo (prompt + metodología): se cachea entre turnos.
        {"type": "text",
         "text": f"{PROMPT_BASE}\n\n# Metodología JHERZ\n\n{metodologia.texto_completo()}",
         "cache_control": {"type": "ephemeral"}},
        # Bloque dinámico: contexto de esta organización.
        {"type": "text",
         "text": (f"# Organización actual\nNombre: {org['nombre']}\nSector: {org.get('sector') or 'sin dato'}\n"
                  f"Plan: {org.get('plan') or metodologia.PLAN_PENDIENTE}\n"
                  f"Fase actual: {fase['id']} · {fase['nombre']}")},
    ]


def _a_dict(bloque) -> dict:
    return bloque.model_dump(exclude_none=True) if hasattr(bloque, "model_dump") else bloque


def conversar(organizacion_id: str, mensaje: str, cliente: anthropic.Anthropic | None = None) -> dict:
    cliente = cliente or anthropic.Anthropic(api_key=config.anthropic_api_key or None)
    repo = Repositorio(organizacion_id)
    ejecutor = Ejecutor(repo, recuperador.buscar, recuperador.documentos)

    # Presupuesto mensual de tokens según el plan
    tope_mes = repo.politica()["analisis"]["max_tokens_mes"]
    if repo.consumo_mes() >= tope_mes:
        return {"respuesta": "Esta organización alcanzó el presupuesto de análisis del mes según su plan. "
                             "El consultor puede ampliar el plan para continuar.", "acciones": [],
                "presupuesto_agotado": True}

    nuevos: list[dict] = [{"role": "user", "content": [{"type": "text", "text": mensaje}]}]
    acciones: list[dict] = []
    sistema = _sistema(repo)

    for _ in range(config.alix_max_pasos_herramientas):
        resp = cliente.messages.create(
            model=config.alix_modelo,
            max_tokens=4096,
            system=sistema,
            tools=ESQUEMAS,
            messages=repo.historial() + nuevos,
        )
        u = resp.usage
        repo.registrar_consumo(config.alix_modelo, u.input_tokens, u.output_tokens,
                               getattr(u, "cache_read_input_tokens", 0) or 0,
                               getattr(u, "cache_creation_input_tokens", 0) or 0)
        contenido = [_a_dict(b) for b in resp.content]
        nuevos.append({"role": "assistant", "content": contenido})

        if resp.stop_reason != "tool_use":
            break

        resultados = []
        for b in contenido:
            if b["type"] == "tool_use":
                salida = ejecutor.ejecutar(b["name"], b["input"])
                acciones.append({"herramienta": b["name"], "entrada": b["input"]})
                resultados.append({"type": "tool_result", "tool_use_id": b["id"], "content": salida})
        nuevos.append({"role": "user", "content": resultados})

    repo.guardar_mensajes(nuevos)
    texto = "\n".join(b["text"] for b in nuevos[-1]["content"] if b.get("type") == "text") \
        if nuevos[-1]["role"] == "assistant" else "Alcancé el límite de pasos; continúa la conversación."
    return {"respuesta": texto, "acciones": acciones}
