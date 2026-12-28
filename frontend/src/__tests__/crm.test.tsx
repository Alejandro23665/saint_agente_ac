import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { storeSession } from "../api/client";
import type { Activity, ConversationRecord, Customer, Tag } from "../api/crm";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const ME = { id: "u1", email: "andre@saint.ai", full_name: "Andre Pérez" };

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeCustomer(): Customer {
  return {
    id: "k1",
    name: "Luisa Pérez",
    phone: "+584121111111",
    email: "luisa@example.test",
    company: "Tienda Central",
    location: "Caracas",
    origin: "whatsapp",
    status: "customer",
    owner_user_id: "u1",
    first_seen_at: "2026-11-10T10:00:00Z",
    last_seen_at: "2026-11-16T12:00:00Z",
    consent: "granted",
    consent_at: "2026-11-10T10:00:00Z",
    consent_evidence: "WhatsApp",
    preferred_channel: "whatsapp",
    ai_context_allowed: true,
    tags: [],
    values: {},
    duplicates: [],
  };
}

function renderApp(path: string) {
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
  sessionStorage.clear();
});

test("renombra y elimina etiquetas desde la configuración de clientes", async () => {
  let tags: Tag[] = [{ id: "t1", name: "Mayorista" }];
  const tenant = { id: "ten1", name: "Panadería Prueba", slug: "panaderia", role: "owner" };
  const session = {
    access_token: "pase",
    expires_at: new Date(Date.now() + 900_000).toISOString(),
    user: ME,
    tenants: [tenant],
    active_tenant: tenant,
  };

  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const u = new URL(String(input), "http://x");
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;

    if (u.pathname === "/auth/refresh") return json(200, session);
    if (u.pathname === "/events") return new Response(null, { status: 503 });
    if (u.pathname === "/tenant/members") return json(200, []);
    if (u.pathname === "/customers" && method === "GET") return json(200, { items: [], after: null });
    if (u.pathname === "/customers/fields") return json(200, []);
    if (u.pathname === "/customers/tags" && method === "GET") return json(200, tags);
    if (u.pathname === "/customers/tags/t1" && method === "PATCH") {
      tags = tags.map((tag) => (tag.id === "t1" ? { ...tag, name: body.name } : tag));
      return json(200, tags[0]);
    }
    if (u.pathname === "/customers/tags/t1" && method === "DELETE") {
      tags = tags.filter((tag) => tag.id !== "t1");
      return json(204, null);
    }
    return json(200, []);
  });

  renderApp("/clientes");
  const user = userEvent.setup();

  // Verifica que el acceso a Clientes también existe en la navegación inferior móvil.
  const nav = await screen.findByRole("navigation", { name: "Navegación rápida" });
  expect(within(nav).getByRole("link", { name: "Clientes" })).toHaveAttribute("href", "/clientes");

  await user.click(await screen.findByRole("button", { name: "Etiquetas y campos" }));
  const dialog = await screen.findByRole("dialog", { name: "Etiquetas y campos" });
  expect(await within(dialog).findByText("Mayorista")).toBeInTheDocument();

  await user.click(within(dialog).getByRole("button", { name: "Renombrar" }));
  const input = within(dialog).getByLabelText("Nombre de la etiqueta");
  await user.clear(input);
  await user.type(input, "VIP");
  await user.click(within(dialog).getByRole("button", { name: "Guardar etiqueta" }));
  expect(await within(dialog).findByText("VIP")).toBeInTheDocument();

  await user.click(within(dialog).getByRole("button", { name: "Eliminar" }));
  expect(within(dialog).queryByText("VIP")).not.toBeInTheDocument();
});

test("marca tareas vencidas y enlaza conversaciones abiertas a la bandeja", async () => {
  const customer = makeCustomer();
  const activities: Activity[] = [
    {
      id: "a1",
      kind: "task",
      body: "Llamar para seguimiento",
      due_on: "2020-01-10",
      completed_at: null,
      created_at: "2026-11-10T10:00:00Z",
      created_by: "u1",
    },
    {
      id: "a2",
      kind: "task",
      body: "Enviar catálogo",
      due_on: "2099-12-31",
      completed_at: null,
      created_at: "2026-11-11T10:00:00Z",
      created_by: "u1",
    },
  ];
  const history: ConversationRecord[] = [
    { id: "c-open", status: "open", created_at: "2026-11-15T10:00:00Z", last_message_at: "2026-11-16T12:00:00Z" },
    { id: "c-closed", status: "closed", created_at: "2026-11-10T10:00:00Z", last_message_at: "2026-11-10T12:00:00Z" },
  ];

  const tenant = { id: "ten1", name: "Panadería Prueba", slug: "panaderia", role: "owner" };
  const session = {
    access_token: "pase",
    expires_at: new Date(Date.now() + 900_000).toISOString(),
    user: ME,
    tenants: [tenant],
    active_tenant: tenant,
  };

  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const u = new URL(String(input), "http://x");
    if (u.pathname === "/auth/refresh") return json(200, session);
    if (u.pathname === "/events") return new Response(null, { status: 503 });
    if (u.pathname === "/tenant/members") return json(200, []);
    if (u.pathname === "/customers/fields") return json(200, []);
    if (u.pathname === "/customers/k1") return json(200, customer);
    if (u.pathname === "/customers/k1/activities") return json(200, { items: activities, after: null });
    if (u.pathname === "/customers/k1/conversations") return json(200, { items: history, after: null });
    return json(200, []);
  });

  renderApp("/clientes/k1");
  const user = userEvent.setup();
  await screen.findByRole("heading", { name: "Luisa Pérez" });

  await user.click(screen.getByRole("button", { name: "Tareas" }));
  expect(await screen.findByText("Vencida")).toBeInTheDocument();
  expect(screen.getByText("Pendiente")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Historial" }));
  const links = await screen.findAllByRole("link", { name: /Conversación del/ });
  expect(links[0]).toHaveAttribute("href", "/bandeja/c-open");
  expect(links[1]).toHaveAttribute("href", "/historial/c-closed");
});
