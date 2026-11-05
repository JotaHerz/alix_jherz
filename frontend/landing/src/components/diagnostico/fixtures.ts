// Encuesta sintética para las pruebas: la lógica no depende de ninguna pregunta real.
import type { Encuesta } from "./tipos";

export const ENCUESTA: Encuesta = {
  version: 7,
  titulo: "Encuesta de prueba",
  escala: { "1": "Nada", "2": "Poco", "3": "Algo", "4": "Bastante", "5": "Mucho" },
  secciones: [
    {
      titulo: "Contexto",
      preguntas: [
        { id: "uno", tipo: "seleccion", texto: "¿Pregunta uno?", opciones: [{ id: "a", etiqueta: "Opción A" }, { id: "b", etiqueta: "Opción B" }] },
        {
          id: "varias",
          tipo: "multiple",
          obligatoria: false,
          max_opciones: 2,
          texto: "¿Pregunta múltiple?",
          opciones: [{ id: "x", etiqueta: "Equis" }, { id: "y", etiqueta: "Ye" }, { id: "z", etiqueta: "Zeta" }],
        },
      ],
    },
    { titulo: "Madurez", preguntas: [{ id: "dos", tipo: "escala", texto: "¿Pregunta de escala?" }] },
    { titulo: "Cierre", preguntas: [{ id: "tres", tipo: "escala", texto: "¿Última pregunta?" }] },
  ],
};
