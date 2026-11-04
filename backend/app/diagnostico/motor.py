"""Motor del diagnóstico público: puro y determinístico, sin BD ni LLM (spec 001, plan §5)."""
from dataclasses import dataclass

from app import metodologia
from app.diagnostico.casos_uso import matriz, seleccionar_casos
from app.diagnostico.lead_score import calcular_lead_score
from app.diagnostico.valor import estimar_valor
from app.diagnostico.versiones import versiones
from app.rutas.criticidad import desde_respuestas


class ErrorValidacion(ValueError):
    def __init__(self, campo: str, motivo: str):
        super().__init__(f"{campo}: {motivo}")
        self.campo = campo
        self.motivo = motivo


@dataclass(frozen=True)
class Diagnostico:
    indice_global: float           # 1–5, con 2 decimales
    indice: int                    # 0–100
    nivel: int                     # 1–5
    nombre_nivel: str
    dimensiones: list[dict]        # orden de la rúbrica: ejes del radar
    fortalezas: list[dict]
    brechas: list[dict]            # todas las dimensiones, de menor a mayor puntaje
    bloqueantes: list[dict]
    mensaje_bloqueantes: str | None
    rutas: list[dict]
    recomendacion_plan: dict
    casos_uso: list[dict]          # 3 a 5, de mayor a menor afinidad
    matriz: list[dict]             # impacto/esfuerzo de esos casos
    valor_estimado: list[dict]     # uno por caso, orientativo
    lead_score_inicial: int        # INTERNO, nunca va al prospecto: 0–100 con verificado = 0
    peso_correo_verificado: int    # INTERNO: se guarda para que un YAML nuevo no altere el puntaje al verificar
    versiones: dict


def indice_100(indice_global: float) -> int:
    """floor((g − 1) / 4 × 100) con enteros: con decimales binarios, g = 1,2 daría 4 y no 5."""
    return (round(indice_global * 100) - 100) // 4


def _validar_pregunta(pregunta: dict, valor: object) -> None:
    campo, tipo = pregunta["id"], pregunta["tipo"]
    if tipo == "escala":
        if type(valor) is not int or not 1 <= valor <= 5:
            raise ErrorValidacion(campo, "escala")
    elif tipo == "texto":
        if not isinstance(valor, str):
            raise ErrorValidacion(campo, "texto")
        if len(valor) > pregunta.get("max_caracteres", len(valor)):
            raise ErrorValidacion(campo, "longitud")
    else:
        ids = [o["id"] for o in pregunta["opciones"]]
        elegidas = valor if tipo == "multiple" else [valor]
        if not isinstance(elegidas, list) or not all(isinstance(e, str) and e in ids for e in elegidas):
            raise ErrorValidacion(campo, "opcion")
        if len(set(elegidas)) < len(elegidas):
            raise ErrorValidacion(campo, "repetida")
        if len(elegidas) > pregunta.get("max_opciones", len(elegidas)):
            raise ErrorValidacion(campo, "maximo")


def validar(respuestas: dict, encuesta: dict | None = None) -> None:
    """Lanza ErrorValidacion con el primer problema, en el orden de la encuesta."""
    encuesta = encuesta or metodologia.encuesta()
    preguntas = [p for s in encuesta["secciones"] for p in s["preguntas"]]
    for pregunta in preguntas:
        valor = respuestas.get(pregunta["id"])
        if valor in (None, "", []):
            if pregunta.get("obligatoria", True):
                raise ErrorValidacion(pregunta["id"], "faltante")
            continue
        _validar_pregunta(pregunta, valor)
    conocidas = {p["id"] for p in preguntas}
    for campo in respuestas:
        if campo not in conocidas:
            raise ErrorValidacion(campo, "desconocida")


def _dimension(d: dict) -> dict:
    return {"dimension": d["dimension"], "nombre": d["nombre"], "puntaje": d["puntaje"], "nivel": d["nivel"]}


def _bloqueantes(rutas: list[dict], reglas: dict) -> list[dict]:
    """`rutas` ya viene de la más a la menos crítica (calcular_rutas)."""
    minimo = metodologia.rutas()["niveles"][reglas["nivel_minimo"]]
    return [{"ruta": r["ruta"], "nombre": r["nombre"], "nivel": r["nivel"], "criticidad": r["criticidad"],
             "explicacion": reglas["explicaciones"][r["ruta"]]}
            for r in rutas if r["criticidad"] >= minimo][:reglas["maximo"]]


def diagnosticar(respuestas: dict) -> Diagnostico:
    validar(respuestas)
    base = desde_respuestas(respuestas)
    puntuacion = base["puntuacion"]
    informe = metodologia.catalogo_informe()
    politica = metodologia.politica_lead_score()
    orden =list(metodologia.rubrica_madurez()["dimensiones"])

    brechas = [_dimension(d) for d in puntuacion["dimensiones"]]     # puntuar ordena por puntaje ascendente
    dimensiones = sorted(brechas, key=lambda d: orden.index(d["dimension"]))
    fortalezas = sorted(dimensiones, key=lambda d: -d["puntaje"])[:informe["fortalezas"]["cantidad"]]
    bloqueantes = _bloqueantes(base["rutas"], informe["bloqueantes"])
    casos = seleccionar_casos(respuestas["ctx_sector"], respuestas.get("ctx_dolores") or [], base["rutas"],
                              puntuacion["nivel_global"])

    return Diagnostico(
        indice_global=puntuacion["indice_global"],
        indice=indice_100(puntuacion["indice_global"]),
        nivel=puntuacion["nivel_global"],
        nombre_nivel=puntuacion["descripcion_nivel"].split(" — ")[0],
        dimensiones=dimensiones,
        fortalezas=fortalezas,
        brechas=brechas,
        bloqueantes=bloqueantes,
        mensaje_bloqueantes=None if bloqueantes else informe["bloqueantes"]["sin_bloqueantes"],
        rutas=base["rutas"],
        recomendacion_plan=base["recomendacion_plan"],
        casos_uso=casos,
        matriz=matriz(casos),
        valor_estimado=[estimar_valor(c, respuestas["ctx_tamano"]) for c in casos],
        lead_score_inicial=calcular_lead_score(respuestas, puntuacion["nivel_global"], politica=politica),
        peso_correo_verificado=politica["pesos"]["correo_verificado"],
        versiones=versiones(),
    )
