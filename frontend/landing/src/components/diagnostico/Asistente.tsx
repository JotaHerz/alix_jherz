// Cuestionario, registro y resultado (REQ-2.x, 3.x, 4.x). Las preguntas salen de GET /publico/encuesta.
import { useCallback, useEffect, useRef, useState } from "react";
import { enviarEvento } from "./eventos";
import { alternar, avanzar, ESTADO_INICIAL, type Estado, progreso, responder, respuestasParaEnviar, volver } from "./maquina";
import { PasoRegistro } from "./PasoRegistro";
import { PasoResultado } from "./PasoResultado";
import { borrar, guardar, restaurar } from "./persistencia";
import { PreguntaCampo } from "./PreguntaCampo";
import type { DatosRegistro, Resultado } from "./registro";
import type { Encuesta } from "./tipos";
import "./asistente.css";

const SECCION_REGISTRO = "registro"; // el servidor la acepta además de los títulos de la encuesta

interface Props {
  api: string;
  sitioTurnstile?: string;
}

export function Asistente({ api, sitioTurnstile = "" }: Props) {
  const [encuesta, setEncuesta] = useState<Encuesta | null>(null);
  const [fallo, setFallo] = useState(false);
  const [estado, setEstado] = useState<Estado>(ESTADO_INICIAL);
  const [final, setFinal] = useState<{ resultado: Resultado; datos: DatosRegistro } | null>(null);
  const titulo = useRef<HTMLHeadingElement>(null);
  const contenedor = useRef<HTMLDivElement>(null);
  const yaInicio = useRef(false);
  const seccionMostrada = useRef<string | null>(null);

  const cargar = useCallback(async () => {
    setFallo(false);
    try {
      const respuesta = await fetch(`${api}/publico/encuesta`);
      if (!respuesta.ok) throw new Error(String(respuesta.status));
      const datos: Encuesta = await respuesta.json();
      const restaurado = restaurar(datos);
      yaInicio.current = restaurado !== null;
      if (restaurado) setEstado(restaurado);
      setEncuesta(datos);
    } catch {
      setFallo(true);
    }
  }, [api]);

  useEffect(() => {
    enviarEvento(api, "visita");
    void cargar();
  }, [api, cargar]);

  useEffect(() => {
    if (encuesta && !final) guardar(encuesta.version, estado);
  }, [encuesta, estado, final]);

  // Quien cierra o se va a mitad de camino abandona en la sección que tenía a la vista.
  const seccionActual = encuesta && !final && (estado.paso === "registro" ? SECCION_REGISTRO : encuesta.secciones[estado.seccion].titulo);
  useEffect(() => {
    if (!seccionActual || !yaInicio.current) return;
    const alSalir = () => enviarEvento(api, "abandono_seccion", seccionActual);
    window.addEventListener("pagehide", alSalir);
    return () => window.removeEventListener("pagehide", alSalir);
  }, [api, seccionActual, estado.respuestas]);

  // Al cambiar de sección, el foco va al título: un lector de pantalla debe enterarse del cambio.
  const clavePaso = encuesta ? (final ? "resultado" : `${estado.paso}-${estado.seccion}`) : null;
  useEffect(() => {
    if (clavePaso === null) return;
    if (seccionMostrada.current !== null && seccionMostrada.current !== clavePaso) {
      titulo.current?.focus();
      window.scrollTo(0, 0);
    }
    seccionMostrada.current = clavePaso;
  }, [clavePaso]);

  // Tras un intento fallido, el foco va a la primera pregunta sin responder.
  useEffect(() => {
    if (estado.errores.length === 0) return;
    contenedor.current?.querySelector<HTMLInputElement>(`[data-pregunta="${estado.errores[0]}"] input`)?.focus();
  }, [estado.errores]);

  if (fallo) {
    return (
      <div className="asistente" role="alert">
        <h1 className="asistente-titulo">No pudimos cargar el cuestionario</h1>
        <p className="asistente-texto">Revise su conexión e intente de nuevo. Sus respuestas guardadas no se pierden.</p>
        <button type="button" className="boton" onClick={() => void cargar()}>Reintentar</button>
      </div>
    );
  }
  if (!encuesta) return <p className="asistente asistente-texto" role="status">Cargando el cuestionario…</p>;

  const cambiar = (nuevo: Estado) => {
    if (!yaInicio.current) {
      yaInicio.current = true;
      enviarEvento(api, "inicio"); // empezó de verdad: respondió algo, no solo abrió la página
    }
    setEstado(nuevo);
  };

  if (final) {
    return (
      <div className="asistente">
        <h1 className="asistente-titulo" tabIndex={-1} ref={titulo}>Su resultado</h1>
        <PasoResultado api={api} resultado={final.resultado} datos={final.datos} />
      </div>
    );
  }

  const avance = progreso(estado, encuesta);
  const barra = (
    <div className="progreso">
      <p>
        {estado.paso === "registro" ? "Cuestionario completo" : `Sección ${avance.seccion} de ${avance.total}`} · {avance.porcentaje} %
      </p>
      <div role="progressbar" aria-label="Avance del cuestionario" aria-valuemin={0} aria-valuemax={100} aria-valuenow={avance.porcentaje} className="barra">
        <span style={{ width: `${avance.porcentaje}%` }} />
      </div>
    </div>
  );

  if (estado.paso === "registro") {
    return (
      <div className="asistente" ref={contenedor}>
        {barra}
        <h1 className="asistente-titulo" tabIndex={-1} ref={titulo}>Ya casi terminamos</h1>
        <PasoRegistro
          api={api}
          sitioTurnstile={sitioTurnstile}
          respuestas={respuestasParaEnviar(estado, encuesta)}
          onVolver={() => setEstado(volver(estado))}
          onResultado={(resultado, datos) => {
            borrar(); // REQ-2.7: las respuestas no se quedan en el navegador tras registrarse
            setFinal({ resultado, datos });
          }}
        />
      </div>
    );
  }

  const seccion = encuesta.secciones[estado.seccion];
  return (
    <div className="asistente" ref={contenedor}>
      {barra}
      <h1 className="asistente-titulo" tabIndex={-1} ref={titulo}>{seccion.titulo}</h1>
      {seccion.preguntas.map((pregunta) => (
        <PreguntaCampo
          key={pregunta.id}
          pregunta={pregunta}
          escala={encuesta.escala}
          valor={estado.respuestas[pregunta.id]}
          error={estado.errores.includes(pregunta.id)}
          onResponder={(valor) => cambiar(responder(estado, pregunta.id, valor))}
          onAlternar={(opcionId) => cambiar(alternar(estado, pregunta, opcionId))}
        />
      ))}
      <div className="acciones">
        {estado.seccion > 0 && (
          <button type="button" className="boton-secundario" onClick={() => setEstado(volver(estado))}>Volver</button>
        )}
        <button type="button" className="boton" onClick={() => setEstado(avanzar(estado, encuesta))}>Continuar</button>
      </div>
    </div>
  );
}
