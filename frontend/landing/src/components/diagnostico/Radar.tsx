// Radar por dimensión en SVG propio, sin librería (plan §9). Los ejes llevan número y la leyenda el nombre: los nombres
// largos no caben alrededor del gráfico en un teléfono.
import type { Dimension } from "./registro";

const LADO = 320;
const CENTRO = LADO / 2;
const RADIO = 125;
const ESCALA_MAXIMA = 5;

function punto(indice: number, total: number, radio: number): [number, number] {
  const angulo = (2 * Math.PI * indice) / total - Math.PI / 2;
  return [CENTRO + radio * Math.cos(angulo), CENTRO + radio * Math.sin(angulo)];
}

function poligono(puntos: Array<[number, number]>): string {
  return puntos.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
}

export function Radar({ dimensiones }: { dimensiones: Dimension[] }) {
  const total = dimensiones.length;
  const descripcion = dimensiones.map((d) => `${d.nombre}: ${d.puntaje}`).join(", ");
  return (
    <div className="radar">
      <svg viewBox={`0 0 ${LADO} ${LADO}`} role="img" aria-label={`Puntaje por dimensión, de 1 a 5. ${descripcion}`}>
        {[1, 2, 3, 4, 5].map((anillo) => (
          <polygon key={anillo} className="radar-rejilla" points={poligono(dimensiones.map((_, i) => punto(i, total, (RADIO * anillo) / ESCALA_MAXIMA)))} />
        ))}
        {dimensiones.map((d, i) => {
          const [x, y] = punto(i, total, RADIO);
          const [tx, ty] = punto(i, total, RADIO + 16);
          return (
            <g key={d.dimension}>
              <line data-eje={i} className="radar-rejilla" x1={CENTRO} y1={CENTRO} x2={x} y2={y} />
              <text className="radar-numero" x={tx} y={ty} textAnchor="middle" dominantBaseline="central">{i + 1}</text>
            </g>
          );
        })}
        <polygon data-serie="puntajes" className="radar-serie" points={poligono(dimensiones.map((d, i) => punto(i, total, (RADIO * d.puntaje) / ESCALA_MAXIMA)))} />
      </svg>
      <ol className="radar-leyenda">
        {dimensiones.map((d) => (
          <li key={d.dimension}><span>{d.nombre}</span> <strong>{d.puntaje.toLocaleString("es-CO", { maximumFractionDigits: 1 })}</strong></li>
        ))}
      </ol>
    </div>
  );
}
