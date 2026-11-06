// REQ-8.1: consulta, actualización o supresión. Aquí solo se pide: el titular confirma desde el enlace que le llega a su correo.
import { useRef, useState } from "react";
import "../diagnostico/asistente.css";

type Tipo = "consulta" | "actualizacion" | "supresion";
type Campo = "correo" | "tipo" | "detalle";
type Errores = Partial<Record<Campo, string>>;

const OPCIONES: Array<{ id: Tipo; etiqueta: string }> = [
  { id: "consulta", etiqueta: "Consultar mis datos" },
  { id: "actualizacion", etiqueta: "Actualizar mis datos" },
  { id: "supresion", etiqueta: "Eliminar mis datos" },
];
const CORREO = /^[^@\s]+@[^@\s]+\.[^@\s]+$/; // la misma regla del servidor, que es la autoridad
const LARGO_DETALLE = 2000;
const SIN_CONEXION = "No pudimos enviar su solicitud. Revise su conexión e intente de nuevo.";

function validar(correo: string, tipo: Tipo | null): Errores {
  const errores: Errores = {};
  if (!CORREO.test(correo)) errores.correo = "Escriba un correo válido.";
  if (!tipo) errores.tipo = "Elija qué quiere hacer con sus datos.";
  return errores;
}

export function FormularioDerechos({ api }: { api: string }) {
  const [correo, setCorreo] = useState("");
  const [tipo, setTipo] = useState<Tipo | null>(null);
  const [detalle, setDetalle] = useState("");
  const [errores, setErrores] = useState<Errores>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [confirmacion, setConfirmacion] = useState<string | null>(null);
  const enCurso = useRef(false); // el estado tarda un render: con esto, un doble clic no alcanza a enviar dos veces

  const interpretarRechazo = (cuerpo: unknown) => {
    const lista = (cuerpo as { detail?: { errores?: unknown } } | null)?.detail?.errores;
    if (!Array.isArray(lista) || lista.length === 0) {
      setGeneral(SIN_CONEXION);
      return;
    }
    const campos: Errores = {};
    let otro: string | null = null;
    for (const { campo, mensaje } of lista as Array<{ campo: string | null; mensaje: string }>) {
      if (campo === "correo" || campo === "tipo" || campo === "detalle") campos[campo] = mensaje;
      else otro ??= mensaje;
    }
    setErrores(campos);
    setGeneral(otro);
  };

  const enviar = async (evento: { preventDefault(): void }) => {
    evento.preventDefault();
    if (enCurso.current) return;
    const limpio = correo.trim();
    const encontrados = validar(limpio, tipo);
    setErrores(encontrados);
    setGeneral(null);
    if (Object.keys(encontrados).length > 0) return;
    enCurso.current = true;
    setEnviando(true);
    try {
      const respuesta = await fetch(`${api}/publico/derechos`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ correo: limpio, tipo, ...(detalle.trim() ? { detalle: detalle.trim() } : {}) }),
      });
      const cuerpo: unknown = await respuesta.json().catch(() => null);
      if (respuesta.ok) setConfirmacion((cuerpo as { mensaje?: string } | null)?.mensaje ?? "Recibimos su solicitud.");
      else interpretarRechazo(cuerpo);
    } catch {
      setGeneral(SIN_CONEXION);
    }
    enCurso.current = false;
    setEnviando(false);
  };

  if (confirmacion) return <p className="asistente-texto" role="status">{confirmacion}</p>;

  return (
    <form onSubmit={(e) => void enviar(e)} noValidate>
      <div className="campos">
        <div className="campo">
          <label htmlFor="derechos-correo">Correo</label>
          <input
            id="derechos-correo"
            type="email"
            autoComplete="email"
            value={correo}
            aria-invalid={errores.correo ? true : undefined}
            aria-describedby={errores.correo ? "error-derechos-correo" : undefined}
            onChange={(e) => setCorreo(e.target.value)}
          />
          {errores.correo && <p className="mensaje-error" id="error-derechos-correo" role="alert">{errores.correo}</p>}
        </div>
      </div>

      <fieldset className="derechos-opciones">
        <legend>¿Qué quiere hacer?</legend>
        {OPCIONES.map((o) => (
          <label key={o.id}>
            <input type="radio" name="tipo" checked={tipo === o.id} onChange={() => setTipo(o.id)} />
            <span>{o.etiqueta}</span>
          </label>
        ))}
        {errores.tipo && <p className="mensaje-error" role="alert">{errores.tipo}</p>}
      </fieldset>

      <div className="campo derechos-detalle">
        <label htmlFor="derechos-detalle">Detalle (opcional)</label>
        <textarea
          id="derechos-detalle"
          rows={4}
          maxLength={LARGO_DETALLE}
          value={detalle}
          aria-invalid={errores.detalle ? true : undefined}
          aria-describedby="derechos-nota"
          onChange={(e) => setDetalle(e.target.value)}
        />
        <p className="nota-politica" id="derechos-nota">Cuéntenos qué necesita. No incluya datos sensibles, como información de salud o documentos de identidad.</p>
        {errores.detalle && <p className="mensaje-error" role="alert">{errores.detalle}</p>}
      </div>

      {general && <p className="mensaje-error general" role="alert">{general}</p>}
      <div className="acciones">
        <button type="submit" className="boton" disabled={enviando} aria-busy={enviando}>{enviando ? "Enviando…" : "Enviar la solicitud"}</button>
      </div>
    </form>
  );
}
