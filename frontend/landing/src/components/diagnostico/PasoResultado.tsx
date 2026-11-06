// REQ-4.1 y 4.2. Muestra solo lo que devuelve la API: casos de uso y valor van en el informe, y el lead score nunca sale.
import { enviarEvento } from "./eventos";
import { Radar } from "./Radar";
import { type DatosRegistro, type Resultado, urlAgenda } from "./registro";

const NIVELES_BLOQUEANTE: Record<string, string> = { critica: "Crítico", alta: "Alto", media: "Medio", baja: "Bajo" };

interface Props {
  api: string;
  resultado: Resultado;
  datos: DatosRegistro;
}

export function PasoResultado({ api, resultado, datos }: Props) {
  return (
    <>
      <div className="indice">
        <p className="indice-cifra"><strong>{resultado.indice}</strong> de 100</p>
        <p className="indice-nivel">Nivel {resultado.nivel}: {resultado.nombre_nivel}</p>
      </div>

      <p className="aviso-informe" role="status">Le enviaremos el informe completo a <strong>{datos.correo.trim()}</strong> en unos minutos. Si no lo ve, revise su carpeta de correo no deseado.</p>

      <h2 className="resultado-subtitulo">Su madurez por dimensión</h2>
      <Radar dimensiones={resultado.dimensiones} />

      <h2 className="resultado-subtitulo">Principales bloqueantes</h2>
      {resultado.bloqueantes.length > 0 ? (
        <ul className="bloqueantes">
          {resultado.bloqueantes.map((b) => (
            <li key={b.nombre}><span>{b.nombre}</span> <em>{NIVELES_BLOQUEANTE[b.nivel] ?? b.nivel}</em></li>
          ))}
        </ul>
      ) : (
        <p className="asistente-texto">{resultado.mensaje_bloqueantes}</p>
      )}

      <div className="llamado-agenda">
        <h2 className="resultado-subtitulo">Revisemos juntos sus resultados</h2>
        <p className="asistente-texto">Una sesión de devolución de 30 minutos.</p>
        {resultado.url_agenda ? (
          <a
            className="boton"
            href={urlAgenda(resultado.url_agenda, datos, resultado.diagnostico_id)}
            target="_blank"
            rel="noopener noreferrer"
            onClick={() => enviarEvento(api, "clic_agendar")}
          >
            Agendar sesión de devolución
          </a>
        ) : (
          <p className="asistente-texto">Para agendar su sesión de devolución, escríbanos a <a href="mailto:soluciones@jherz.tech">soluciones@jherz.tech</a>.</p>
        )}
      </div>
    </>
  );
}
