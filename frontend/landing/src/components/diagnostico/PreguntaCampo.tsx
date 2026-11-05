import type { Encuesta, Pregunta, Respuesta } from "./tipos";

interface Props {
  pregunta: Pregunta;
  escala: Encuesta["escala"];
  valor: Respuesta | undefined;
  error: boolean;
  onResponder: (valor: Respuesta) => void;
  onAlternar: (opcionId: string) => void;
}

export function PreguntaCampo({ pregunta, escala, valor, error, onResponder, onAlternar }: Props) {
  const idError = `error-${pregunta.id}`;
  const obligatoria = pregunta.obligatoria !== false;
  const elegidas = Array.isArray(valor) ? valor : [];
  const alTope = pregunta.max_opciones !== undefined && elegidas.length >= pregunta.max_opciones;

  return (
    <fieldset
      className={error ? "pregunta con-error" : "pregunta"}
      data-pregunta={pregunta.id}
      aria-describedby={error ? idError : undefined}
      aria-required={obligatoria}
      aria-invalid={error || undefined}
      role={pregunta.tipo === "multiple" ? "group" : "radiogroup"}
    >
      <legend>
        {pregunta.texto}
        {!obligatoria && <span className="opcional"> (opcional)</span>}
      </legend>

      {pregunta.tipo === "escala" && (
        <div className="opciones escala">
          {Object.entries(escala).map(([numero, etiqueta]) => (
            <label key={numero} className="opcion">
              <input
                type="radio"
                name={pregunta.id}
                checked={valor === Number(numero)}
                onChange={() => onResponder(Number(numero))}
              />
              <span>{etiqueta}</span>
            </label>
          ))}
        </div>
      )}

      {pregunta.tipo === "seleccion" && (
        <div className="opciones">
          {(pregunta.opciones ?? []).map((o) => (
            <label key={o.id} className="opcion">
              <input type="radio" name={pregunta.id} checked={valor === o.id} onChange={() => onResponder(o.id)} />
              <span>{o.etiqueta}</span>
            </label>
          ))}
        </div>
      )}

      {pregunta.tipo === "multiple" && (
        <div className="opciones">
          {(pregunta.opciones ?? []).map((o) => {
            const marcada = elegidas.includes(o.id);
            return (
              <label key={o.id} className={!marcada && alTope ? "opcion inactiva" : "opcion"}>
                <input type="checkbox" checked={marcada} disabled={!marcada && alTope} onChange={() => onAlternar(o.id)} />
                <span>{o.etiqueta}</span>
              </label>
            );
          })}
        </div>
      )}

      {error && (
        <p className="mensaje-error" id={idError} role="alert">
          Esta pregunta es obligatoria.
        </p>
      )}
    </fieldset>
  );
}
