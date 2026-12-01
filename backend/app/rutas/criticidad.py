"""Rutas de criticidad desde la encuesta, recomendación de plan y plan documental con tope.

Flujo: encuesta completa → calcular_rutas (no depende del plan) → recomendar_plan →
la organización elige plan → plan_documental (cupos del plan elegido).
"""
import copy
import unicodedata

from app import metodologia
from app.encuesta.puntuacion import como_lista, preguntas, puntuar


def _sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def nivel(criticidad: int, umbrales: dict) -> str:
    for n, minimo in sorted(umbrales.items(), key=lambda x: -x[1]):
        if criticidad >= minimo:
            return n
    return "baja"


def rutas_relevantes(contexto: dict, config_rutas: dict, encuesta: dict | None = None) -> set[str]:
    """Rutas que el contexto declara relevantes.

    - `seleccion`/`multiple`: las rutas de `rutas_por_opcion` de cada opción elegida.
    - `texto`: palabras clave de `metodologia/rutas.yaml` (sin tildes, por subcadena).
    Las respuestas cerradas no pasan por palabras clave (p. ej. "Gerencia o dirección").
    """
    por_id = preguntas(encuesta or metodologia.encuesta())
    relevantes: set[str] = set()
    textos = []
    for pid, valor in contexto.items():
        p = por_id.get(pid)
        if p is None:
            continue
        if p["tipo"] == "texto":
            textos.append(str(valor or ""))
        elif p["tipo"] in ("seleccion", "multiple"):
            mapa = p.get("rutas_por_opcion", {})
            for opcion in como_lista(valor):
                relevantes.update(mapa.get(opcion, []))
    texto = _sin_tildes(" ".join(textos))
    for clave, cfg in config_rutas["rutas"].items():
        if any(_sin_tildes(pc) in texto for pc in cfg.get("palabras_clave", [])):
            relevantes.add(clave)
    return relevantes


def calcular_rutas(puntuacion: dict, contexto: dict | None = None,
                   config_rutas: dict | None = None, rubrica: dict | None = None,
                   encuesta: dict | None = None) -> list[dict]:
    """puntuacion: salida de encuesta.puntuacion.puntuar. contexto: respuestas ctx_*."""
    config_rutas = config_rutas or metodologia.rutas()
    rubrica = rubrica or metodologia.rubrica_madurez()
    relevantes = rutas_relevantes(contexto or {}, config_rutas, encuesta)

    rutas = []
    for dim in puntuacion["dimensiones"]:
        clave = dim["dimension"]
        cfg = config_rutas["rutas"].get(clave)
        if not cfg:
            continue
        relevante = clave in relevantes
        brecha = (5 - dim["puntaje"]) / 4
        peso = rubrica["dimensiones"][clave].get("peso", 1.0)
        criticidad = min(100, round(brecha * peso * (1.5 if relevante else 1.0) * 100))
        rutas.append({"ruta": clave, "nombre": cfg["nombre"], "puntaje": dim["puntaje"],
                      "criticidad": criticidad, "nivel": nivel(criticidad, config_rutas["niveles"]),
                      "relevante": relevante, "cupo_documentos": 0})   # el cupo lo pone el plan

    rutas.sort(key=lambda r: (-r["criticidad"], -r["relevante"], r["puntaje"]))
    for i, r in enumerate(rutas, 1):
        r["orden"] = i
    return rutas


def plan_documental(rutas: list[dict], politica: dict, config_rutas: dict | None = None) -> list[dict]:
    """Solicitudes de documentos: base + cupo por ruta según el plan, respetando max_archivos_total.

    Reparte por rondas de prioridad: primero el documento imprescindible (prioridad 1) de
    cada ruta, de la más a la menos crítica; luego los de prioridad 2, y así. Así ninguna
    ruta crítica se queda sin su documento clave porque otra acaparó el cupo con
    complementarios. Actualiza rutas[i]['cupo_documentos'] con lo asignado.
    """
    if politica["plan"] == metodologia.PLAN_PENDIENTE:
        raise ValueError("El plan documental se genera después de elegir el plan.")
    config_rutas = config_rutas or metodologia.rutas()
    tope = politica["carga"]["max_archivos_total"]

    solicitudes = [{**d, "ruta": "base"} for d in sorted(config_rutas["documentos_base"], key=lambda d: d["prioridad"])]
    cupo_max = {r["ruta"]: politica["cupo_por_nivel"].get(r["nivel"], 0) for r in rutas}
    pendientes = {r["ruta"]: sorted(config_rutas["rutas"][r["ruta"]]["documentos"], key=lambda d: d["prioridad"])
                  for r in rutas}
    asignados = {r["ruta"]: [] for r in rutas}

    for prioridad in sorted({d["prioridad"] for docs in pendientes.values() for d in docs}):
        for r in rutas:                                   # rutas ya vienen en orden de criticidad
            for d in [d for d in pendientes[r["ruta"]] if d["prioridad"] == prioridad]:
                if len(solicitudes) >= tope or len(asignados[r["ruta"]]) >= cupo_max[r["ruta"]]:
                    break
                asignados[r["ruta"]].append(d)
                solicitudes.append({**d, "ruta": r["ruta"]})

    for r in rutas:
        r["cupo_documentos"] = len(asignados[r["ruta"]])
    # Orden final: base, luego por ruta (más crítica primero) y prioridad
    posicion = {r["ruta"]: r["orden"] for r in rutas} | {"base": 0}
    solicitudes.sort(key=lambda s: (posicion[s["ruta"]], s["prioridad"]))
    for i, s in enumerate(solicitudes, 1):
        s["orden"] = i
    return solicitudes


# --- Recomendación de plan ------------------------------------------------------------
def documentos_necesarios(rutas: list[dict], config_rutas: dict | None = None) -> set[str]:
    """Base + documentos imprescindibles (prioridad 1) de las rutas críticas y altas.

    Las rutas medias y bajas no definen el plan: se trabajan con la encuesta y, si sobra
    cupo, con documentos complementarios.
    """
    config_rutas = config_rutas or metodologia.rutas()
    ids = {d["id"] for d in config_rutas["documentos_base"]}
    for r in rutas:
        max_prioridad = 1 if r["nivel"] in ("critica", "alta") else 0
        ids |= {d["id"] for d in config_rutas["rutas"][r["ruta"]]["documentos"] if d["prioridad"] <= max_prioridad}
    return ids


def recomendar_plan(rutas: list[dict], tamano: str | None = None,
                    config_rutas: dict | None = None) -> dict:
    """Plan más pequeño que cubra la cobertura mínima de documentos necesarios,
    sin bajar del mínimo sugerido por el tamaño de la organización."""
    config_rutas = config_rutas or metodologia.rutas()
    reglas = metodologia.reglas_recomendacion()
    orden = reglas["orden"]
    necesarios = documentos_necesarios(rutas, config_rutas)

    opciones = []
    for plan in orden:
        politica = metodologia.politica_carga(plan)
        copia = copy.deepcopy(rutas)
        pedidos = {s["id"] for s in plan_documental(copia, politica, config_rutas)}
        cubiertos = necesarios & pedidos
        opciones.append({
            "plan": plan,
            "nombre": metodologia.planes()[plan]["nombre"],
            "documentos_solicitados": len(pedidos),
            "cobertura_pct": round(len(cubiertos) / len(necesarios) * 100),
            "rutas_sin_cupo": [r["nombre"] for r in copia if r["nivel"] in ("critica", "alta") and r["cupo_documentos"] == 0],
        })

    por_cobertura = next((o["plan"] for o in opciones if o["cobertura_pct"] >= reglas["cobertura_minima_pct"]),
                         orden[-1])
    minimo_tamano = reglas["minimo_por_tamano"].get(tamano or "", orden[0])
    recomendado = max(por_cobertura, minimo_tamano, key=orden.index)

    criticas = [r["nombre"] for r in rutas if r["nivel"] == "critica"]
    altas = [r["nombre"] for r in rutas if r["nivel"] == "alta"]
    razones = [f"{len(criticas)} ruta(s) crítica(s) y {len(altas)} alta(s): se necesitan unos "
               f"{len(necesarios)} documentos de contexto."]
    elegido = next(o for o in opciones if o["plan"] == recomendado)
    razones.append(f"El plan {elegido['nombre']} pide {elegido['documentos_solicitados']} documentos y cubre "
                   f"el {elegido['cobertura_pct']} % de lo necesario.")
    if recomendado == minimo_tamano and minimo_tamano != por_cobertura:
        razones.append(f"Por el tamaño de la organización ({tamano}) se sugiere como mínimo este plan.")
    if elegido["rutas_sin_cupo"]:
        razones.append("Quedan sin documentos: " + ", ".join(elegido["rutas_sin_cupo"]) +
                       ". ALIX trabajará esas rutas con la encuesta y preguntas al consultor.")

    return {"recomendado": recomendado, "documentos_necesarios": len(necesarios),
            "razones": razones, "opciones": opciones}


def desde_respuestas(respuestas: dict[str, str]) -> dict:
    """Atajo: respuestas de la encuesta → puntuación, rutas y recomendación de plan."""
    contexto = {k: v for k, v in respuestas.items() if k.startswith("ctx_")}
    puntuacion = puntuar({k: v for k, v in respuestas.items() if k not in contexto})
    rutas = calcular_rutas(puntuacion, contexto)
    return {"puntuacion": puntuacion, "rutas": rutas,
            "recomendacion_plan": recomendar_plan(rutas, contexto.get("ctx_tamano"))}
