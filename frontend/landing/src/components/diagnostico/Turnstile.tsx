// Verificación anti-bot (REQ-3.7): invisible salvo ante tráfico sospechoso. Solo se carga al llegar al registro:
// la página principal y el cuestionario no le envían nada a un tercero.
import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";

const SCRIPT = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";

interface ApiTurnstile {
  render(contenedor: HTMLElement, opciones: Record<string, unknown>): string;
  reset(id: string): void;
  remove(id: string): void;
}

declare global {
  interface Window {
    turnstile?: ApiTurnstile;
  }
}

function cargarScript(): Promise<ApiTurnstile> {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  return new Promise((resolver, rechazar) => {
    const script = document.createElement("script");
    script.src = SCRIPT;
    script.async = true;
    script.onload = () => (window.turnstile ? resolver(window.turnstile) : rechazar(new Error("sin turnstile")));
    script.onerror = () => rechazar(new Error("sin turnstile"));
    document.head.appendChild(script);
  });
}

export interface ControlTurnstile {
  reiniciar(): void;
}

interface Props {
  sitio: string;
  onToken: (token: string | null) => void;
  onFallo: () => void;
}

export const Turnstile = forwardRef<ControlTurnstile, Props>(function Turnstile({ sitio, onToken, onFallo }, ref) {
  const contenedor = useRef<HTMLDivElement>(null);
  const widget = useRef<string | null>(null);
  const eventos = useRef({ onToken, onFallo });
  eventos.current = { onToken, onFallo };

  useImperativeHandle(ref, () => ({
    // El token es de un solo uso: tras cualquier rechazo hay que pedir otro.
    reiniciar() {
      eventos.current.onToken(null);
      if (widget.current) window.turnstile?.reset(widget.current);
    },
  }));

  useEffect(() => {
    let vigente = true;
    if (!sitio) {
      eventos.current.onFallo();
      return;
    }
    cargarScript()
      .then((api) => {
        if (!vigente || !contenedor.current) return;
        widget.current = api.render(contenedor.current, {
          sitekey: sitio,
          language: "es",
          appearance: "interaction-only",
          callback: (token: string) => eventos.current.onToken(token),
          "expired-callback": () => eventos.current.onToken(null),
          "error-callback": () => eventos.current.onFallo(),
        });
      })
      .catch(() => {
        if (vigente) eventos.current.onFallo();
      });
    return () => {
      vigente = false;
      if (widget.current) window.turnstile?.remove(widget.current);
      widget.current = null;
    };
  }, [sitio]);

  return <div ref={contenedor} className="turnstile" />;
});
