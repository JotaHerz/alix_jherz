"""Selección de casos de uso del catálogo (spec 001, REQ-2.3, 5.1d) y validador del catálogo.

Las reglas y cifras viven en metodologia/catalogo/casos_uso.yaml; aquí solo se aplican.
"""
from app import metodologia
from app.encuesta.puntuacion import preguntas

TRANSVERSAL = "transversal"
CRITERIOS_1_5 = ("valor", "adopcion", "esfuerzo", "riesgo")
CAMPOS = ("id", "nombre", "descripcion", "tipo", "sectores", "rutas", "dolores",
          "nivel_min", "nivel_max", *CRITERIOS_1_5, "ahorro")


def _orden(caso: dict) -> tuple:
    """Afinidad desc, esfuerzo asc, valor desc, id asc."""
    return (-caso["afinidad"], caso["esfuerzo"], -caso["valor"], caso["id"])


def afinidad(caso: dict, dolores: list[str], nivel_por_ruta: dict[str, str], reglas: dict) -> int:
    por_dolor = reglas["puntos_por_dolor"] * len(set(dolores) & set(caso["dolores"]))
    por_ruta = max((reglas["puntos_por_nivel_ruta"].get(nivel_por_ruta.get(r, ""), 0) for r in caso["rutas"]),
                   default=0)
    return por_dolor + por_ruta


def seleccionar_casos(sector: str, dolores: list[str], rutas: list[dict], nivel_global: int,
                      catalogo: dict | None = None) -> list[dict]:
    """De `minimo` a `maximo` casos. Candidatos: del sector elegido o transversales, y con
    nivel_min ≤ nivel_global ≤ nivel_max. Si faltan, se completa con transversales de habilitación."""
    catalogo = catalogo or metodologia.catalogo_casos()
    reglas = catalogo["seleccion"]
    nivel_por_ruta = {r["ruta"]: r["nivel"] for r in rutas}
    puntuados = [{**c, "afinidad": afinidad(c, dolores, nivel_por_ruta, reglas)} for c in catalogo["casos"]]

    candidatos = sorted((c for c in puntuados
                         if (sector in c["sectores"] or TRANSVERSAL in c["sectores"])
                         and c["nivel_min"] <= nivel_global <= c["nivel_max"]), key=_orden)
    elegidos = candidatos[:reglas["maximo"]]
    if len(elegidos) < reglas["minimo"]:
        ya = {c["id"] for c in elegidos}
        relleno = sorted((c for c in puntuados if c["id"] not in ya and c["tipo"] == "habilitacion"
                          and TRANSVERSAL in c["sectores"]), key=_orden)
        elegidos += relleno[:reglas["minimo"] - len(elegidos)]
    return elegidos


def validar_catalogo(catalogo: dict, encuesta: dict | None = None, config_rutas: dict | None = None) -> list[str]:
    """Errores del catálogo (campos, rangos y referencias a encuesta y rutas). [] si es válido."""
    por_id = preguntas(encuesta or metodologia.encuesta())
    sectores = set(por_id["ctx_sector"]["opciones"]) - {"Otro"} | {TRANSVERSAL}
    dolores = set(por_id["ctx_dolores"]["opciones"])
    tamanos = list(por_id["ctx_tamano"]["opciones"])
    rutas = set((config_rutas or metodologia.rutas())["rutas"])
    tipos = set(catalogo.get("tipos", []))

    errores = [f"costo_hora_cop: falta el tamaño {t}" for t in tamanos
               if not isinstance(catalogo.get("costo_hora_cop", {}).get(t), (int, float))]
    vistos: set[str] = set()
    for c in catalogo.get("casos", []):
        cid = c.get("id", "?")
        e = ["id repetido"] if cid in vistos else []
        vistos.add(cid)
        faltan = [k for k in CAMPOS if k not in c]
        if faltan:
            errores += [f"{cid}: {x}" for x in e + [f"falta el campo {k}" for k in faltan]]
            continue
        if c["tipo"] not in tipos:
            e.append(f"tipo desconocido: {c['tipo']}")
        e += [f"sector desconocido: {s}" for s in c["sectores"] if s not in sectores]
        e += [f"dolor desconocido: {d}" for d in c["dolores"] if d not in dolores]
        e += [f"ruta desconocida: {r}" for r in c["rutas"] if r not in rutas]
        e += [f"{k} debe estar entre 1 y 5" for k in CRITERIOS_1_5 if not 1 <= c[k] <= 5]
        if not 1 <= c["nivel_min"] <= c["nivel_max"] <= 5:
            e.append("nivel_min y nivel_max deben cumplir 1 ≤ nivel_min ≤ nivel_max ≤ 5")
        horas = c["ahorro"].get("horas_tarea_mes", {})
        e += [f"ahorro.horas_tarea_mes: falta el tamaño {t}" for t in tamanos
              if not isinstance(horas.get(t), (int, float)) or horas[t] < 0]
        if not 0 <= c["ahorro"].get("porcentaje", -1) <= 1:
            e.append("ahorro.porcentaje debe estar entre 0 y 1")
        errores += [f"{cid}: {x}" for x in e]
    return errores
