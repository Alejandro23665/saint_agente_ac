import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { storeSession } from "../api/client";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const TENANT = { id: "t1", name: "Panadería Prueba", slug: "panaderia", role: "owner" };
const SESSION = {
  access_token: "pase",
  expires_at: new Date(Date.now() + 900_000).toISOString(),
  user: { id: "u1", email: "andre@saint.ai", full_name: "Andre Pérez" },
  tenants: [TENANT],
  active_tenant: TENANT,
};

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function fakeApi(counts: unknown) {
  const urls: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    urls.push(url);
    const path = new URL(url, "http://x").pathname;
    if (path === "/auth/refresh") return json(200, SESSION);
    if (path === "/events") return new Response(null, { status: 503 });
    if (path === "/conversations/counts") return json(200, counts);
    if (path === "/hours") return json(200, { days: {}, after_hours_message: null, open_now: true, timezone: "America/Caracas", can_edit: true });
    if (path === "/agent") return json(200, { version: 1 });
    return json(200, []);
  });
  return urls;
}

afterEach(() => {
  vi.restoreAllMocks();
  storeSession(null);
  localStorage.clear();
});

test("Inicio muestra los contadores de todas las conversaciones abiertas, sin tope de 100", async () => {
  const urls = fakeApi({ open: 1250, waiting: 37, human: 4, mine: 2 });
  render(
    <MemoryRouter initialEntries={["/"]}>
      <SessionProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </SessionProvider>
    </MemoryRouter>,
  );
  const chatsLink = await screen.findByRole("link", { name: /Conversaciones/ });
  await waitFor(() => expect(chatsLink).toHaveTextContent("1250 abiertas"));
  expect(chatsLink).toHaveTextContent("37");
  expect(screen.queryByText("100+")).not.toBeInTheDocument();
  // Ya no se piden 100 conversaciones solo para contar.
  expect(urls.some((u) => u.includes("limit=100"))).toBe(false);
});

test("el encabezado muestra la navegación y abre las notificaciones con sus accesos", async () => {
  fakeApi({ open: 1, waiting: 3, human: 0, mine: 0 });
  render(
    <MemoryRouter initialEntries={["/"]}>
      <SessionProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </SessionProvider>
    </MemoryRouter>,
  );
  const user = userEvent.setup();
  expect(await screen.findByRole("navigation", { name: "Navegación rápida" })).toBeInTheDocument();
  expect(screen.getByText("Panadería Prueba")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: /Notificaciones/ }));
  const popover = await screen.findByRole("region", { name: "Notificaciones" });
  expect(within(popover).getByRole("link", { name: /3 conversaciones esperan respuesta/ })).toHaveAttribute(
    "href",
    "/bandeja",
  );
  expect(within(popover).getByRole("link", { name: /Conecta WhatsApp o Instagram/ })).toHaveAttribute(
    "href",
    "/cuenta/telefono",
  );
});

test("Inicio sin conversaciones permite buscar y personalizar accesos con teclado", async () => {
  fakeApi({ open: 0, waiting: 0, human: 0, mine: 0 });
  const user = userEvent.setup();
  render(
    <MemoryRouter initialEntries={["/"]}>
      <SessionProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </SessionProvider>
    </MemoryRouter>,
  );

  const home = within(await screen.findByRole("main"));
  expect(await home.findByRole("link", { name: /Conversaciones.*0 abiertas.*0 pendientes/ })).toHaveAttribute(
    "href",
    "/bandeja",
  );
  expect(home.getByText("Sin canales conectados")).toBeInTheDocument();
  expect(home.getByText("Faltan 3 pasos")).toBeInTheDocument();

  const search = home.getByRole("button", { name: /Qué necesitas hacer en Panadería Prueba/ });
  search.focus();
  await user.keyboard("{Enter}");
  expect(await screen.findByRole("dialog", { name: /Buscar o preguntarle a Saint/ })).toBeInTheDocument();
  await user.keyboard("{Escape}");
  expect(search).toHaveFocus();

  home.getByRole("button", { name: "Personalizar" }).focus();
  await user.keyboard("{Enter}");
  const pin = await screen.findByRole("checkbox", { name: "Control de calidad" });
  pin.focus();
  await user.keyboard(" {Escape}");
  expect(home.getByRole("link", { name: "Control de calidad" })).toHaveAttribute("href", "/calidad");
});
