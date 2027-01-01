import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { LandingPage } from "../landing/LandingPage";

afterEach(() => vi.restoreAllMocks());

function setup() {
  render(<MemoryRouter><LandingPage /></MemoryRouter>);
  return userEvent.setup();
}

it("conecta los cuatro casos con funciones de Saint y ofrece la prueba tras la configuración", () => {
  setup();
  const cases = within(screen.getByRole("heading", { name: "¿Cuál describe mejor tu caso?" }).closest("section")!);
  const links = cases.getAllByRole("link");
  expect(links).toHaveLength(4);
  for (const link of links) {
    expect(document.querySelector(link.getAttribute("href")!)?.tagName).toBe("ARTICLE");
  }
  const guide = within(screen.getByRole("heading", { name: /5 minutos/ }).closest("section")!);
  expect(guide.getByRole("heading", { name: "Conecta Instagram o WhatsApp" })).toBeVisible();
  expect(guide.getByRole("link", { name: "Probar gratis" })).toHaveAttribute("href", "/registro");
});

it("muestra ejemplos de respuestas y transcripción al cambiar de modelo", async () => {
  const user = setup();
  await user.click(screen.getByText("Conoce los modelos de IA disponibles"));
  expect(screen.getByText("Gemini · Google")).toBeVisible();
  const panel = screen.getByRole("region", { name: "Modelos de inteligencia artificial" });
  expect(within(panel).queryByRole("link")).toBeNull();
  for (const button of within(panel).getAllByRole("button")) {
    expect(button.querySelector("img")).toHaveAttribute("src");
  }
  await user.click(screen.getByRole("button", { name: "Claude" }));
  expect(within(panel).getByRole("heading")).toHaveTextContent("Mantén el hilo");
  expect(screen.getByText("Claude · Anthropic")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Whisper" }));
  expect(within(panel).getByRole("heading")).toHaveTextContent("Convierte audios");
  expect(screen.getByText("Transcripción")).toBeVisible();
  expect(screen.getByRole("button", { name: "Whisper" })).toHaveAttribute("aria-pressed", "true");
  await user.click(screen.getByRole("button", { name: "Gemini" }));
  expect(within(panel).getByRole("heading")).toHaveTextContent("Responde con tu catálogo");
});

it("reserva posiciones independientes para historias, reels, voz y mensajes", () => {
  setup();
  const hints = document.querySelector(".lp-chat-hints")!;
  const slots = [".lp-story", ".lp-reel", ".lp-voice", ".lp-message"].map(selector => {
    const slot = hints.querySelector(selector)?.parentElement;
    expect(slot?.parentElement).toBe(hints);
    return slot?.className;
  });
  expect(new Set(slots).size).toBe(4);
});

it("centra la portada en el registro y mantiene la demo en la navegación", () => {
  setup();
  const hero = within(screen.getByRole("heading", { level: 1 }).closest("section")!);
  expect(hero.getByRole("link", { name: "Probar un pedido de ejemplo" })).toHaveAttribute("href", "#demo");
  expect(hero.getByRole("link", { name: "Probar gratis" })).toHaveAttribute("href", "/registro");
  expect(hero.queryByRole("button")).toBeNull();
  expect(screen.getByRole("link", { name: "Demo interactiva" })).toHaveAttribute("href", "#demo");
  expect(screen.getByRole("link", { name: "Entrar" })).toHaveAttribute("href", "/iniciar-sesion");
  expect(within(screen.getByRole("contentinfo")).queryByRole("link", { name: /iniciar sesión/i })).toBeNull();
});

it("ofrece la prueba gratuita en cada plan en ambos ciclos", async () => {
  const user = setup();
  for (const cycle of [/Mensual/, /Anual/]) {
    await user.click(screen.getByRole("button", { name: cycle }));
    for (const name of ["Plan Base", "Plan Pro"]) {
      const plan = within(screen.getByRole("heading", { name }).closest("article")!);
      expect(plan.getByRole("link", { name: "Probar gratis" })).toHaveAttribute("href", "/registro");
    }
  }
});

it("exige verificar antes de completar y permite reiniciar la demo", async () => {
  const user = setup();
  expect(screen.queryByText("Marcar completado")).toBeNull();
  await user.click(screen.getByText("Verificar pago"));
  await user.click(screen.getByText("Marcar completado"));
  expect(screen.queryByText("Cancelar pedido")).toBeNull();
  await user.click(screen.getByText("Restablecer datos de ejemplo"));
  expect(screen.getByText("Verificar pago")).toBeVisible();
});

it("oculta el detalle si el filtro no devuelve pedidos", async () => {
  const user = setup();
  await user.click(screen.getByRole("button", { name: "Cancelados 0" }));
  expect(screen.queryByText("Verificar pago")).toBeNull();
  await user.click(screen.getByText("Ver todos"));
  expect(screen.getByText("Verificar pago")).toBeVisible();
});

it("muestra los límites vigentes en lugar de fijar la duración en la portada", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify({ days: 12, replies: 250 })),
  );
  setup();
  expect(await screen.findByText("Prueba gratis · 12 días o 250 respuestas de IA")).toBeVisible();
});

it("conserva el pedido de ejemplo y sus eventos al reiniciar la demo", async () => {
  const user = setup();
  const events: unknown[] = [];
  const record = (e: Event) => events.push((e as CustomEvent).detail);
  window.addEventListener("saint:conversion", record);
  try {
    expect(screen.getByRole("heading", { name: "Pedido #0014" })).toBeVisible();
    await user.click(screen.getByText("Verificar pago"));
    await user.click(screen.getByText("Marcar completado"));
    expect(events).toEqual([
      { event: "demo_verify", scenario: "comida" },
      { event: "demo_complete", scenario: "comida" },
    ]);
    await user.click(screen.getByText("Restablecer datos de ejemplo"));
    expect(screen.getByRole("heading", { name: "Pedido #0014" })).toBeVisible();
    expect(screen.getByText("Verificar pago")).toBeVisible();
  } finally {
    window.removeEventListener("saint:conversion", record);
  }
});

it("muestra el importe total que se consulta por WhatsApp en ambos ciclos", async () => {
  const user = setup();
  const contact = screen.getByRole("link", { name: "Consultar Plan Base por WhatsApp" });
  const message = () => new URL(contact.getAttribute("href")!).searchParams.get("text");
  expect(message()).toContain("mensual ($35/mes)");
  await user.click(screen.getByRole("button", { name: /Anual/ }));
  expect(screen.getByText(/Pago anual de \$336/)).toBeVisible();
  expect(message()).toContain("anual ($336/año)");
});
