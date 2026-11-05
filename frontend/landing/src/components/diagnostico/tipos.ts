// Forma de GET /publico/encuesta. El contenido viene siempre de la API (REQ-2.8).
export interface Opcion {
  id: string;
  etiqueta: string;
}

export interface Pregunta {
  id: string;
  tipo: "seleccion" | "multiple" | "escala";
  texto: string;
  opciones?: Opcion[];
  obligatoria?: boolean;
  max_opciones?: number;
}

export interface Seccion {
  titulo: string;
  preguntas: Pregunta[];
}

export interface Encuesta {
  version: number;
  titulo: string;
  escala: Record<string, string>;
  secciones: Seccion[];
}

export type Respuesta = string | number | string[];
export type Respuestas = Record<string, Respuesta>;
