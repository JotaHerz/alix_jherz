"""Casos de uso del diagnóstico público: selección, matriz y validador del catálogo (spec REQ-2.3, 5.1d-e).

Puro y determinístico. Pesos, desempate y máximo salen del bloque `seleccion:` de casos_uso.yaml.
"""
import copy
from datetime import date

from app import metodologia
from app.portafolio.priorizacion import priorizar

TRANSVERSAL = "transversal"
CAMPOS_ESCALA = ("valor", "adopcion", "esfuerzo", "riesgo")
CAMPOS_MATRIZ = ("id", "nombre", "valor", "esfuerzo", "puntaje", "cuadrante", "ola")
CAMPOS_CASO = ("id", "nombre", "descripcion", "tipo", "sectores", "rutas", "dolores", "nivel_min", "nivel_max",
               *CAMPOS_ESCALA, "ahorro")


def _es_candidato(caso: dict, sector: str, nivel_global: int) -> bool:
    return (sector in caso["sectores"] or TRANSVERSAL in caso["sectores"]) \
        and caso["nivel_min"] <= nivel_global <= caso["nivel_max"]


def _afinidad(caso: dict, dolores: list[str], niveles: dict[str, str], seleccion: dict) -> int:
    coincidencias = len(set(dolores) & set(caso["dolores"]))
    pesos = seleccion["peso_criticidad"]
    criticidad = max((pesos[niveles[r]] for r in caso["rutas"] if r in niveles), default=0)
    return seleccion["peso_dolor"] * coincidencias + criticidad


def seleccionar_casos(sector: str, dolores: list[str], rutas: list[dict], nivel_global: int,
                      catalogo: dict | None = None) -> list[dict]:
    """Candidatos por sector y nivel; afinidad desc y luego el desempate del catálogo. Devuelve copias."""
    catalogo = catalogo or metodologia.catalogo_casos_uso()
    seleccion = catalogo["seleccion"]
    niveles = {r["ruta"]: r["nivel"] for r in rutas}
    casos = [{**copy.deepcopy(c), "afinidad": _afinidad(c, dolores, niveles, seleccion)}
             for c in catalogo["casos"] if _es_candidato(c, sector, nivel_global)]
    for criterio in reversed(seleccion["desempate"]):           # sort es estable: del último al primero
        casos.sort(key=lambda c: c[criterio["campo"]], reverse=criterio["orden"] == "desc")
    casos.sort(key=lambda c: -c["afinidad"])
    return casos[:seleccion["maximo"]]


def matriz(casos: list[dict], rubrica: dict | None = None) -> list[dict]:
    """Matriz impacto/esfuerzo con la rúbrica de priorización (REQ-5.1e)."""
    return [{campo: fila[campo] for campo in CAMPOS_MATRIZ} for fila in priorizar(casos, rubrica)]


# --- Validador ------------------------------------------------------------------------------
def _ids_opciones(encuesta: dict, pregunta_id: str) -> set[str]:
    for seccion in encuesta["secciones"]:
        for pregunta in seccion["preguntas"]:
            if pregunta["id"] == pregunta_id:
                return {o["id"] for o in pregunta["opciones"]}
    raise ValueError(f"La encuesta no tiene la pregunta {pregunta_id}")


def _es_numero(valor: object) -> bool:
    return type(valor) in (int, float)


def _errores_validacion(bloque: object) -> list[str]:
    if not isinstance(bloque, dict) or bloque.get("estado") not in ("pendiente", "validado"):
        return ["validacion: estado debe ser pendiente o validado"]
    if bloque["estado"] == "validado" and not (bloque.get("validado_por") and isinstance(bloque.get("fecha"), date)):
        return ["validacion: validado exige validado_por y fecha (AAAA-MM-DD)"]
    return []


def _errores_seleccion(seleccion: dict, niveles_ruta: set[str]) -> list[str]:
    errores = []
    if not _es_numero(seleccion.get("peso_dolor")) or seleccion["peso_dolor"] < 0:
        errores.append("seleccion.peso_dolor debe ser un número mayor o igual a 0")
    pesos = seleccion.get("peso_criticidad") or {}
    if set(pesos) != niveles_ruta or not all(_es_numero(p) and p >= 0 for p in pesos.values()):
        errores.append(f"seleccion.peso_criticidad debe traer {sorted(niveles_ruta)} con números mayores o iguales a 0")
    desempate = seleccion.get("desempate") or []
    if not desempate or desempate[-1].get("campo") != "id":
        errores.append("seleccion.desempate debe terminar en id para que el orden sea total")
    for criterio in desempate:
        if criterio.get("campo") not in CAMPOS_CASO or criterio.get("orden") not in ("asc", "desc"):
            errores.append(f"seleccion.desempate tiene un criterio inválido: {criterio}")
    minimo, maximo = seleccion.get("minimo_candidatos"), seleccion.get("maximo")
    if type(minimo) is not int or minimo < 1:
        errores.append("seleccion.minimo_candidatos debe ser un entero mayor o igual a 1")
    elif type(maximo) is not int or maximo < minimo:
        errores.append("seleccion.maximo debe ser un entero mayor o igual a minimo_candidatos")
    rango = seleccion.get("rango_valor")
    if not _es_numero(rango) or not 0 < rango < 1:
        errores.append("seleccion.rango_valor debe estar entre 0 y 1")
    if "orientativa" not in str(seleccion.get("rotulo_valor", "")).lower():
        errores.append("seleccion.rotulo_valor debe decir orientativa (REQ-5.3)")
    if "promesa" not in str(seleccion.get("aviso_valor", "")).lower():
        errores.append("seleccion.aviso_valor debe aclarar que no es una promesa (REQ-5.3)")
    if not seleccion.get("formula_valor"):
        errores.append("seleccion.formula_valor es obligatoria (REQ-5.2)")
    return errores


def _errores_ahorro(caso_id: str, ahorro: dict, tamanos: set[str]) -> list[str]:
    errores = []
    horas = ahorro.get("horas_tarea_mes") or {}
    if set(horas) != tamanos or not all(_es_numero(h) and h >= 0 for h in horas.values()):
        errores.append(f"{caso_id}: horas_tarea_mes debe traer cada tamaño con un número mayor o igual a 0")
    porcentaje = ahorro.get("porcentaje")
    if not _es_numero(porcentaje) or not 0 <= porcentaje <= 1:
        errores.append(f"{caso_id}: porcentaje debe estar entre 0 y 1")
    return errores


def _errores_caso(caso: dict, tipos: set, sectores: set[str], rutas: set[str], dolores: set[str],
                  tamanos: set[str]) -> list[str]:
    caso_id = caso.get("id", "?")
    faltan = [c for c in CAMPOS_CASO if c not in caso]
    if faltan:
        return [f"{caso_id}: faltan {', '.join(faltan)}"]
    errores = []
    if caso["tipo"] not in tipos:
        errores.append(f"{caso_id}: tipo desconocido {caso['tipo']}")
    if not caso["sectores"] or not set(caso["sectores"]) <= sectores | {TRANSVERSAL}:
        errores.append(f"{caso_id}: sectores vacíos o desconocidos")
    if not caso["rutas"] or not set(caso["rutas"]) <= rutas:
        errores.append(f"{caso_id}: rutas vacías o desconocidas")
    if not set(caso["dolores"]) <= dolores:
        errores.append(f"{caso_id}: dolores desconocidos")
    for campo in ("nivel_min", "nivel_max", *CAMPOS_ESCALA):
        if type(caso[campo]) is not int or not 1 <= caso[campo] <= 5:
            errores.append(f"{caso_id}: {campo} debe ser un entero de 1 a 5")
    if not errores and caso["nivel_min"] > caso["nivel_max"]:
        errores.append(f"{caso_id}: nivel_min mayor que nivel_max")
    return errores + _errores_ahorro(caso_id, caso["ahorro"], tamanos)


def _errores_cobertura(casos: list[dict], sectores: set[str], minimo: int) -> list[str]:
    errores = []
    for sector in sorted(sectores):
        for nivel_global in range(1, 6):
            cantidad = sum(_es_candidato(c, sector, nivel_global) for c in casos)
            if cantidad < minimo:
                errores.append(f"Sector {sector}, nivel {nivel_global}: {cantidad} candidatos, se exigen {minimo}")
    return errores


def validar_catalogo(catalogo: dict, encuesta: dict | None = None, config_rutas: dict | None = None) -> list[str]:
    """Lista de problemas del catálogo; vacía si es válido."""
    encuesta = encuesta or metodologia.encuesta()
    config_rutas = config_rutas or metodologia.rutas()
    sectores = _ids_opciones(encuesta, "ctx_sector")
    tamanos = _ids_opciones(encuesta, "ctx_tamano")
    dolores = _ids_opciones(encuesta, "ctx_dolores")
    seleccion = catalogo.get("seleccion") or {}

    errores = _errores_validacion(catalogo.get("validacion"))
    errores += _errores_seleccion(seleccion, set(config_rutas["niveles"]))
    costos = catalogo.get("costo_hora_cop") or {}
    if set(costos) != tamanos or not all(_es_numero(c) and c > 0 for c in costos.values()):
        errores.append("costo_hora_cop debe traer cada tamaño con un número mayor que 0")

    casos = catalogo.get("casos") or []
    ids = [c.get("id") for c in casos]
    errores += [f"id repetido: {i}" for i in sorted({i for i in ids if ids.count(i) > 1}, key=str)]
    errores_casos = [e for c in casos
                     for e in _errores_caso(c, set(catalogo.get("tipos") or []), sectores, set(config_rutas["rutas"]),
                                            dolores, tamanos)]
    errores += errores_casos
    if not errores_casos and type(seleccion.get("minimo_candidatos")) is int:   # con casos mal formados no se puede contar
        errores += _errores_cobertura(casos, sectores, seleccion["minimo_candidatos"])
    return errores
