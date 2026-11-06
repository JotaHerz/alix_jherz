import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, type Mock, vi } from "vitest";
import { FormularioDerechos } from "./FormularioDerechos";

const GENERICO = "Si ese correo tiene datos con nosotros, le enviamos un enlace para confirmar la solicitud.";
let fetchFalso: Mock;

function json(status: number, cuerpo: unknown) {
  return new Response(JSON.stringify(cuerpo), { status });
}

function cuerpoEnviado() {
  return JSON.parse(fetchFalso.mock.calls[0][1].body);
}

beforeEach(() => {
  fetchFalso = vi.fn(async () => json(202, { mensaje: GENERICO }));
  vi.stubGlobal("fetch", fetchFalso);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("FormularioDerechos", () => {
  it("envía correo, tipo y detalle y muestra la respuesta del servidor, que no revela si el correo existe", async () => {
    const u = userEvent.setup();
    render(<FormularioDerechos api="https://api" />);
    await u.type(screen.getByLabelText("Correo"), " ana@empresa.co ");
    await u.click(screen.getByLabelText("Actualizar mis datos"));
    await u.type(screen.getByLabelText(/Detalle/), "Mi teléfono cambió");
    await u.click(screen.getByRole("button", { name: "Enviar la solicitud" }));

    expect(await screen.findByRole("status")).toHaveProperty("textContent", GENERICO);
    expect(fetchFalso.mock.calls[0][0]).toBe("https://api/publico/derechos");
    expect(cuerpoEnviado()).toEqual({ correo: "ana@empresa.co", tipo: "actualizacion", detalle: "Mi teléfono cambió" });
    expect(screen.queryByRole("button", { name: "Enviar la solicitud" })).toBeNull();
  });

  it("no manda el detalle si está vacío", async () => {
    const u = userEvent.setup();
    render(<FormularioDerechos api="https://api" />);
    await u.type(screen.getByLabelText("Correo"), "ana@empresa.co");
    await u.click(screen.getByLabelText("Eliminar mis datos"));
    await u.click(screen.getByRole("button", { name: "Enviar la solicitud" }));
    await screen.findByRole("status");
    expect(cuerpoEnviado()).toEqual({ correo: "ana@empresa.co", tipo: "supresion" });
  });

  it("ninguna opción viene marcada y se exige elegir una", async () => {
    const u = userEvent.setup();
    render(<FormularioDerechos api="https://api" />);
    for (const opcion of screen.getAllByRole("radio")) expect((opcion as HTMLInputElement).checked).toBe(false);
    await u.type(screen.getByLabelText("Correo"), "ana@empresa.co");
    await u.click(screen.getByRole("button", { name: "Enviar la solicitud" }));
    expect(await screen.findByText("Elija qué quiere hacer con sus datos.")).toBeTruthy();
    expect(fetchFalso).not.toHaveBeenCalled();
  });

  it("muestra el error de correo junto al campo y no envía", async () => {
    const u = userEvent.setup();
    render(<FormularioDerechos api="https://api" />);
    await u.type(screen.getByLabelText("Correo"), "sin-arroba");
    await u.click(screen.getByLabelText("Consultar mis datos"));
    await u.click(screen.getByRole("button", { name: "Enviar la solicitud" }));
    expect(await screen.findByText("Escriba un correo válido.")).toBeTruthy();
    expect(screen.getByLabelText("Correo").getAttribute("aria-invalid")).toBe("true");
    expect(fetchFalso).not.toHaveBeenCalled();
  });

  it("muestra el error por campo que devuelve el servidor", async () => {
    fetchFalso.mockResolvedValueOnce(json(422, { detail: { errores: [{ campo: "detalle", mensaje: "Este dato tiene caracteres no válidos." }] } }));
    const u = userEvent.setup();
    render(<FormularioDerechos api="https://api" />);
    await u.type(screen.getByLabelText("Correo"), "ana@empresa.co");
    await u.click(screen.getByLabelText("Consultar mis datos"));
    await u.click(screen.getByRole("button", { name: "Enviar la solicitud" }));
    expect(await screen.findByText("Este dato tiene caracteres no válidos.")).toBeTruthy();
  });

  it("explica el límite de intentos y permite reintentar", async () => {
    fetchFalso.mockResolvedValueOnce(json(429, { detail: { errores: [{ campo: null, mensaje: "Demasiados intentos. Intente más tarde." }] } }));
    const u = userEvent.setup();
    render(<FormularioDerechos api="https://api" />);
    await u.type(screen.getByLabelText("Correo"), "ana@empresa.co");
    await u.click(screen.getByLabelText("Consultar mis datos"));
    await u.click(screen.getByRole("button", { name: "Enviar la solicitud" }));
    expect(await screen.findByText("Demasiados intentos. Intente más tarde.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Enviar la solicitud" })).toBeTruthy();
  });

  it("sin conexión ofrece reintentar y conserva lo escrito", async () => {
    fetchFalso.mockRejectedValueOnce(new TypeError("sin red"));
    const u = userEvent.setup();
    render(<FormularioDerechos api="https://api" />);
    await u.type(screen.getByLabelText("Correo"), "ana@empresa.co");
    await u.click(screen.getByLabelText("Consultar mis datos"));
    await u.click(screen.getByRole("button", { name: "Enviar la solicitud" }));
    expect(await screen.findByText(/No pudimos enviar su solicitud/)).toBeTruthy();
    expect((screen.getByLabelText("Correo") as HTMLInputElement).value).toBe("ana@empresa.co");
  });

  it("un doble clic envía una sola solicitud", async () => {
    const u = userEvent.setup();
    render(<FormularioDerechos api="https://api" />);
    await u.type(screen.getByLabelText("Correo"), "ana@empresa.co");
    await u.click(screen.getByLabelText("Consultar mis datos"));
    await u.dblClick(screen.getByRole("button", { name: "Enviar la solicitud" }));
    await screen.findByRole("status");
    expect(fetchFalso).toHaveBeenCalledTimes(1);
  });

  it("no guarda nada en el navegador", async () => {
    const u = userEvent.setup();
    localStorage.clear();
    sessionStorage.clear();
    render(<FormularioDerechos api="https://api" />);
    await u.type(screen.getByLabelText("Correo"), "ana@empresa.co");
    await u.click(screen.getByLabelText("Consultar mis datos"));
    await u.click(screen.getByRole("button", { name: "Enviar la solicitud" }));
    await screen.findByRole("status");
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });
});
