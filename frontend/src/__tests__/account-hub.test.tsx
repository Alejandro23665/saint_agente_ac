import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { storeSession } from "../api/client";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function fakeApi(opts: { instagram?: unknown[]; numbers?: unknown[]; facebook?: boolean }) {
  const calls: { method: string; url: string }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    calls.push({ method, url });
    if (url === "/auth/refresh") {
      const tenant = { id: "t1", name: "Sabor de Casa", slug: "sabor", role: "owner" };
      return json(200, {
        access_token: "pase",
        expires_at: new Date(Date.now() + 900_000).toISOString(),
        user: { id: "u1", email: "ana@negocio.com", full_name: "Ana", is_platform_admin: false },
        tenants: [tenant],
        active_tenant: tenant,
      });
    }
    const profile = { id: "juan", name: "Juan", is_active: true, version: 1, can_edit: true };
    if (url === "/agents") return json(200, [profile]);
    if (url === "/agent" || url.startsWith("/agent?")) return json(200, {
      ...profile, instructions: "", tone: "amigable", model: "saint",
    });
    if (url === "/tenant") {
      return json(200, {
        id: "t1",
        name: "Sabor de Casa",
        slug: "sabor",
        country_code: "VE",
        timezone: "America/Caracas",
        business_type: "Restaurantes y gastronomía",
        description: "Comida casera",
        address: "Av. Principal, Chacao",
        city: "Caracas",
        state: "Miranda",
        my_role: "owner",
        can_edit: true,
        can_manage_members: true,
      });
    }
    if (url === "/instagram" && method === "GET") return json(200, opts.instagram ?? []);
    if (url === "/instagram/methods") return json(200, { instagram: true, facebook: opts.facebook ?? true });
    if (url.startsWith("/instagram/") && method === "DELETE") return json(204, null);
    if (url.startsWith("/instagram/facebook/pages")) return json(200, []);
    if (url === "/numbers") return json(200, opts.numbers ?? []);
    if (url === "/hours") {
      return json(200, { days: {}, after_hours_message: null, open_now: true, timezone: "America/Caracas", can_edit: true });
    }
    return json(200, []);
  });
  return calls;
}

function instagramAccount(over: Record<string, unknown> = {}) {
  return {
    id: "i1",
    username: "@saborcasa",
    status: "open",
    connected_at: "2026-11-01T10:00:00Z",
    token_expires_at: "2027-01-01T10:00:00Z",
    connect_method: "instagram",
    ...over,
  };
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <SessionProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </SessionProvider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
  storeSession(null);
  localStorage.clear();
});

test("Configurar cuenta muestra las cuatro tarjetas y cada una lleva a su pantalla", async () => {
  fakeApi({ instagram: [], numbers: [] });
  renderAt("/cuenta");
  const user = userEvent.setup();

  for (const title of ["Tu negocio", "Horario y atención", "Configurar teléfono", "Configurar Instagram"]) {
    expect(await screen.findByRole("link", { name: new RegExp(title) })).toBeInTheDocument();
  }

  await user.click(screen.getByRole("link", { name: /Tu negocio/ }));
  const business = await screen.findByRole("region", { name: "Negocio" });
  expect(within(business).getByLabelText("Nombre del negocio")).toHaveValue("Sabor de Casa");
  expect(within(business).getByLabelText("Sector")).toHaveValue("Restaurantes y gastronomía");
  expect(await screen.findByDisplayValue("Av. Principal, Chacao")).toBeInTheDocument();

  await user.click(screen.getByRole("link", { name: "← Configurar cuenta" }));
  expect(await screen.findByRole("link", { name: /Horario y atención/ })).toBeInTheDocument();
});

test("Sin Facebook Login configurado, solo se ofrece conectar con Instagram", async () => {
  fakeApi({ instagram: [], facebook: false });
  renderAt("/cuenta/instagram");
  expect(await screen.findByRole("button", { name: "Conectar con Instagram" }, { timeout: 4000 })).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByRole("button", { name: "Conectar con Facebook" })).not.toBeInTheDocument());
});

test("Instagram sin cuenta invita a conectar; con cuenta, la muestra y deja desconectar", async () => {
  fakeApi({ instagram: [] });
  const first = renderAt("/cuenta/instagram");
  expect(await screen.findByRole("button", { name: "Conectar con Instagram" }, { timeout: 4000 })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Conectar con Facebook" })).toBeInTheDocument();
  expect(screen.getByText(/Ten la cuenta de Instagram como profesional/)).toBeInTheDocument();
  first.unmount();
  vi.restoreAllMocks();
  storeSession(null);

  const calls = fakeApi({ instagram: [instagramAccount()] });
  renderAt("/cuenta/instagram");
  expect(await screen.findByText("@saborcasa", {}, { timeout: 4000 })).toBeInTheDocument();
  expect(screen.getByText(/Inicio de sesión de Instagram/)).toBeInTheDocument();
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Desconectar" }));
  const dialog = await screen.findByRole("dialog");
  await user.click(within(dialog).getByRole("button", { name: "Desconectar" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/instagram/i1")).toBe(true));
});

test("al volver de Meta, el panel avisa del resultado", async () => {
  fakeApi({ instagram: [] });
  const view = renderAt("/cuenta/instagram?error=La%20autorizaci%C3%B3n%20venci%C3%B3");
  expect(await screen.findByText("La autorización venció", {}, { timeout: 4000 })).toBeInTheDocument();
  view.unmount();
  vi.restoreAllMocks();
  storeSession(null);

  fakeApi({ instagram: [] });
  renderAt("/cuenta/instagram?ok=1");
  expect(await screen.findByText("Instagram conectado", {}, { timeout: 4000 })).toBeInTheDocument();
});

test("Configurar teléfono lista los números registrados", async () => {
  fakeApi({
    instagram: [],
    numbers: [{ id: "n1", phone: "+584121234567", status: "open", groups_enabled: false, last_connected_at: null, created_at: "2026-11-01T10:00:00Z" }],
  });
  renderAt("/cuenta/telefono");
  expect(await screen.findByText("+58 412 1234567", {}, { timeout: 4000 })).toBeInTheDocument();
});

test("un agente tiene ficha propia y el inventario ofrece tres fuentes", async () => {
  fakeApi({ instagram: [], numbers: [] });
  renderAt("/agente");
  const user = userEvent.setup();
  await user.click(await screen.findByRole("link", { name: "Configurar" }));
  const sections = await screen.findByRole("navigation", { name: "Secciones del agente" });
  expect(within(sections).getByRole("link", { name: "Personalidad" })).toHaveAttribute("href", "/agente/personalidad?perfil=juan");
  expect(within(sections).getByRole("link", { name: "Conocimiento" })).toHaveAttribute("href", "/agente/contenido?perfil=juan");
  await user.click(within(sections).getByRole("link", { name: "Catálogo" }));
  const importControl = await screen.findByText("Importar o conectar");
  await user.click(importControl);
  expect(screen.getByRole("link", { name: "Subir un PDF como conocimiento" })).toHaveAttribute("href", "/agente/contenido?perfil=juan");
  expect(screen.getByRole("link", { name: "Conectar una fuente externa" })).toHaveAttribute("href", "/agente/catalogo/fuentes?perfil=juan");
  expect(within(importControl.closest("details")!).getByRole("link", { name: "Cargar varios con el asistente" })).toHaveAttribute("href", "/agente/catalogo/crear?perfil=juan");
});
