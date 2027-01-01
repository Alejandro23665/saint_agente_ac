import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Concepts } from "../design/Concepts";

beforeEach(() => {
  history.replaceState(null, "", "/propuestas.html");
  // jsdom aún no incluye el comportamiento nativo de los diálogos.
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
    this.dispatchEvent(new Event("close"));
  };
});

test("compara las tres vistas conservando pagos simulados y permite reiniciar", async () => {
  const user = userEvent.setup();
  const fetchSpy = vi.spyOn(window, "fetch");
  try {
    render(<Concepts />);
    expect(screen.getByText("Saint IA")).toBeVisible();
    await user.click(screen.getByRole("button", {name: "Móvil"}));
    expect(screen.getByRole("button", {name: "Móvil"})).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", {name: "A Minimalista"}));
    await user.click(screen.getByRole("button", {name: /Lucas Ríos/}));
    await user.click(within(screen.getByRole("dialog")).getByText("Verificar pago"));
    await user.click(screen.getByRole("button", {name: "C Ejecutiva"}));
    expect(location.hash).toBe("#c");
    expect(screen.getByText("$945 verificados")).toBeVisible();
    expect(screen.getByText("$195 pendientes")).toBeVisible();
    expect(screen.queryByText("Lucas Ríos")).toBeNull();
    await user.click(screen.getByRole("button", {name: "Restablecer ejemplo"}));
    expect(screen.getByText("$280 pendientes")).toBeVisible();
    expect(fetchSpy).not.toHaveBeenCalled();
  } finally { fetchSpy.mockRestore(); }
});

test("abre la tarea sugerida, filtra los chats y alterna la gráfica", async () => {
  const user = userEvent.setup();
  render(<Concepts />);
  await user.click(screen.getByRole("button", { name: "B Asistente" }));
  await user.click(screen.getByText("Continuar con Ana"));
  await user.click(screen.getByRole("button", {name: "Responder"}));
  await user.click(screen.getByRole("button", {name: "1 chat"}));
  expect(screen.getByText("Sofía Mora")).toBeVisible();
  expect(screen.queryByText("Ana Salas")).toBeNull();
  await user.click(screen.getByText("Volver al inicio"));
  await user.click(screen.getByText("Ver pedidos"));
  expect(screen.getByRole("img", {name: /Hoy 8/})).toBeVisible();
});

test("A+B sugiere la siguiente tarea y mantiene los cambios al comparar", async () => {
  const user = userEvent.setup();
  render(<Concepts />);
  expect(screen.getByRole("button", { name: "A+B Combinada" })).toHaveAttribute("aria-pressed", "true");
  await user.click(screen.getByRole("button", { name: "Responder a Ana" }));
  await user.click(screen.getByRole("button", { name: "Responder" }));
  await user.click(screen.getByRole("button", { name: "A Minimalista" }));
  await user.click(screen.getByRole("button", { name: "A+B Combinada" }));
  expect(location.hash).toBe("#ab");
  await user.click(screen.getByRole("button", { name: "Revisar pago de Lucas" }));
  await user.click(screen.getByRole("button", { name: "Verificar pago" }));
  expect(screen.getByText("$945 verificados")).toBeVisible();
  expect(screen.getByText("Responder a Sofía")).toBeVisible();
});
