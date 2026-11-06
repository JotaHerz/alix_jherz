// REQ-3.1 a 3.7: datos, autorizaciones separadas y sin premarcar, con el texto que sirve la API.
import { useCallback, useEffect, useRef, useState } from "react";
import { claveEnvio, nuevaClaveEnvio } from "./persistencia";
import {
  armarCuerpo, type Autorizacion, CAMPO_AUTORIZACION, DATOS_VACIOS, type DatosRegistro, enviarDiagnostico, type Errores,
  FINALIDAD_CONTENIDO, FINALIDAD_INFORME, type Resultado, validar,
} from "./registro";
import type { Respuestas } from "./tipos";
import { type ControlTurnstile, Turnstile } from "./Turnstile";

const CAMPOS: Array<{ id: keyof DatosRegistro; etiqueta: string; tipo: string; autocompletar: string }> = [
  { id: "nombre", etiqueta: "Nombre", tipo: "text", autocompletar: "name" },
  { id: "correo", etiqueta: "Correo", tipo: "email", autocompletar: "email" },
  { id: "organizacion", etiqueta: "Organización", tipo: "text", autocompletar: "organization" },
  { id: "cargo", etiqueta: "Cargo", tipo: "text", autocompletar: "organization-title" },
  { id: "ciudad", etiqueta: "Ciudad", tipo: "text", autocompletar: "address-level2" },
  { id: "telefono", etiqueta: "Teléfono (opcional)", tipo: "tel", autocompletar: "tel" },
];
const VERIFICANDO = "Estamos terminando una verificación de seguridad. Intente de nuevo en unos segundos.";
const SIN_VERIFICACION = "No pudimos cargar la verificación de seguridad. Recargue la página; sus respuestas siguen guardadas.";

interface Props {
  api: string;
  sitioTurnstile: string;
  respuestas: Respuestas;
  onVolver: () => void;
  onResultado: (resultado: Resultado, datos: DatosRegistro) => void;
}

export function PasoRegistro({ api, sitioTurnstile, respuestas, onVolver, onResultado }: Props) {
  const [autorizacion, setAutorizacion] = useState<Autorizacion | null>(null);
  const [falloCarga, setFalloCarga] = useState(false);
  const [datos, setDatos] = useState<DatosRegistro>(DATOS_VACIOS);
  const [aceptaInforme, setAceptaInforme] = useState(false);
  const [aceptaContenido, setAceptaContenido] = useState(false);
  const [errores, setErrores] = useState<Errores>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [trampa, setTrampa] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const [sinVerificacion, setSinVerificacion] = useState(false);
  const enCurso = useRef(false); // el estado tarda un render: con esto, un doble clic no alcanza a enviar dos veces
  const formulario = useRef<HTMLFormElement>(null);
  const turnstile = useRef<ControlTurnstile>(null);

  const cargarAutorizacion = useCallback(async () => {
    setFalloCarga(false);
    try {
      const respuesta = await fetch(`${api}/publico/autorizacion`);
      const cuerpo: Autorizacion = await respuesta.json();
      if (!respuesta.ok || !Array.isArray(cuerpo.finalidades)) throw new Error("autorización ilegible");
      setAutorizacion(cuerpo);
    } catch {
      setFalloCarga(true);
    }
  }, [api]);

  useEffect(() => {
    void cargarAutorizacion();
  }, [cargarAutorizacion]);

  useEffect(() => {
    if (Object.keys(errores).length > 0) formulario.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  }, [errores]);

  const enviar = async (evento: { preventDefault(): void }) => {
    evento.preventDefault();
    if (enCurso.current || !autorizacion) return;
    const encontrados = validar(datos, aceptaInforme);
    setErrores(encontrados);
    if (Object.keys(encontrados).length > 0) {
      setGeneral(null);
      return;
    }
    if (!token) {
      setGeneral(sinVerificacion ? SIN_VERIFICACION : VERIFICANDO);
      return;
    }
    enCurso.current = true;
    setEnviando(true);
    setGeneral(null);
    const cuerpo = armarCuerpo({ respuestas, datos, aceptaContenido, version: autorizacion.version, token, trampa });
    const respuesta = await enviarDiagnostico(api, claveEnvio(), cuerpo);
    enCurso.current = false;
    setEnviando(false);
    if (respuesta.tipo === "resultado") {
      onResultado(respuesta.resultado, datos);
      return;
    }
    turnstile.current?.reiniciar();
    if (respuesta.claveUsada) nuevaClaveEnvio();
    if (respuesta.versionVieja) {
      setAceptaInforme(false);
      setAceptaContenido(false);
      void cargarAutorizacion();
    }
    setErrores(respuesta.campos);
    setGeneral(respuesta.general);
  };

  if (falloCarga) {
    return (
      <div role="alert">
        <p className="asistente-texto">No pudimos cargar la autorización de datos. Sus respuestas siguen guardadas.</p>
        <button type="button" className="boton" onClick={() => void cargarAutorizacion()}>Reintentar</button>
      </div>
    );
  }
  if (!autorizacion) return <p className="asistente-texto" role="status">Cargando…</p>;

  const informe = autorizacion.finalidades.find((f) => f.id === FINALIDAD_INFORME);
  const contenido = autorizacion.finalidades.find((f) => f.id === FINALIDAD_CONTENIDO);

  return (
    <form ref={formulario} onSubmit={(e) => void enviar(e)} noValidate>
      <p className="asistente-texto">Déjenos sus datos para mostrarle su resultado y enviarle el informe.</p>
      <div className="campos">
        {CAMPOS.map((c) => (
          <div className="campo" key={c.id}>
            <label htmlFor={`campo-${c.id}`}>{c.etiqueta}</label>
            <input
              id={`campo-${c.id}`}
              type={c.tipo}
              autoComplete={c.autocompletar}
              value={datos[c.id]}
              aria-invalid={errores[c.id] ? true : undefined}
              aria-describedby={errores[c.id] ? `error-${c.id}` : undefined}
              onChange={(e) => {
                setDatos({ ...datos, [c.id]: e.target.value });
                setErrores(({ [c.id]: _quitado, ...resto }) => resto);
              }}
            />
            {errores[c.id] && <p className="mensaje-error" id={`error-${c.id}`} role="alert">{errores[c.id]}</p>}
          </div>
        ))}
      </div>

      {/* Campo trampa (REQ-3.7): una persona no lo ve ni lo alcanza con el teclado. */}
      <div className="trampa" aria-hidden="true">
        <label>Sitio web<input type="text" tabIndex={-1} autoComplete="off" value={trampa} onChange={(e) => setTrampa(e.target.value)} /></label>
      </div>

      <div className="autorizaciones">
        {informe && (
          <div className="autorizacion">
            <label>
              <input
                type="checkbox"
                checked={aceptaInforme}
                aria-invalid={errores[CAMPO_AUTORIZACION] ? true : undefined}
                aria-describedby={errores[CAMPO_AUTORIZACION] ? "error-autorizacion" : undefined}
                onChange={(e) => {
                  setAceptaInforme(e.target.checked);
                  setErrores(({ [CAMPO_AUTORIZACION]: _quitado, ...resto }) => resto);
                }}
              />
              <span>{informe.texto}</span>
            </label>
            {errores[CAMPO_AUTORIZACION] && <p className="mensaje-error" id="error-autorizacion" role="alert">{errores[CAMPO_AUTORIZACION]}</p>}
          </div>
        )}
        {contenido && (
          <div className="autorizacion">
            <label>
              <input type="checkbox" checked={aceptaContenido} onChange={(e) => setAceptaContenido(e.target.checked)} />
              <span>{contenido.texto} <em className="opcional">(opcional)</em></span>
            </label>
          </div>
        )}
        <p className="nota-politica">Conozca cómo tratamos sus datos en la <a href={autorizacion.politica_url} target="_blank" rel="noopener">política de tratamiento de datos</a>.</p>
      </div>

      <Turnstile ref={turnstile} sitio={sitioTurnstile} onToken={setToken} onFallo={() => setSinVerificacion(true)} />
      {general && <p className="mensaje-error general" role="alert">{general}</p>}

      <div className="acciones">
        <button type="button" className="boton-secundario" onClick={onVolver} disabled={enviando}>Volver</button>
        <button type="submit" className="boton" disabled={enviando} aria-busy={enviando}>{enviando ? "Enviando…" : "Ver mi resultado"}</button>
      </div>
    </form>
  );
}
