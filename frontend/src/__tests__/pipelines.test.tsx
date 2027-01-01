import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { storeSession } from "../api/client";
import type { SalesOpportunity, SalesPipeline } from "../api/pipelines";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const ME = { id: "u1", email: "andre@saint.ai", full_name: "Andre Pérez" };

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderApp(path = "/embudos") {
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

test("muestra el tablero de embudos, mueve una oportunidad de etapa y la marca ganada", async () => {
  const pipelines: SalesPipeline[] = [
    {
      id: "p1",
      name: "Ventas principales",
      description: null,
      position: 0,
      is_archived: false,
      created_at: "2026-12-28T02:00:00Z",
      updated_at: "2026-12-28T02:00:00Z",
      stages: [
        { id: "s1", pipeline_id: "p1", name: "Nuevo prospecto", position: 0, color: "slate", default_probability: 10 },
        { id: "s2", pipeline_id: "p1", name: "Propuesta enviada", position: 1, color: "indigo", default_probability: 60 },
      ],
    },
  ];
  let opps: SalesOpportunity[] = [
    {
      id: "o1",
      pipeline_id: "p1",
      stage_id: "s1",
      contact_id: "k1",
      contact_name: "Luisa Pérez",
      contact_phone: "+584121111111",
      conversation_id: "c1",
      catalog_item_id: null,
      title: "Pedido corporativo",
      interest_item: "Pack mensual",
      estimated_value: "300.00",
      currency: "USD",
      owner_user_id: "u1",
      origin: "whatsapp",
      probability: 10,
      expected_close_date: null,
      status: "open",
      closed_at: null,
      close_reason: null,
      created_at: "2026-12-28T02:00:00Z",
      updated_at: "2026-12-28T02:00:00Z",
    },
  ];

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
    if (u.pathname === "/pipelines" && method === "GET") return json(200, pipelines);
    if (u.pathname === "/pipelines/opportunities" && method === "GET") {
      const status = u.searchParams.get("status");
      return json(200, status ? opps.filter((o) => o.status === status) : opps);
    }
    if (u.pathname === "/pipelines/opportunities/o1" && method === "GET") return json(200, { ...opps[0], events: [] });
    if (u.pathname === "/pipelines/opportunities/o1" && method === "PATCH") {
      opps = opps.map((o) => (o.id === "o1" ? { ...o, ...body } : o));
      return json(200, { ...opps[0], events: [] });
    }
    return json(200, []);
  });

  renderApp("/embudos");
  const user = userEvent.setup();

  expect(await screen.findByText("Pedido corporativo")).toBeInTheDocument();

  // Mover de etapa
  await user.click(screen.getByRole("button", { name: "Pedido corporativo" }));
  const panel = await screen.findByRole("complementary", { name: "Pedido corporativo" });
  await user.selectOptions(await within(panel).findByLabelText("Mover a etapa"), "s2");
  expect(opps[0].stage_id).toBe("s2");

  // Marcar como ganada y verificar aviso de que no confirma pago
  await user.click(within(panel).getByRole("button", { name: "Marcar ganada" }));
  const modal = await screen.findByRole("dialog", { name: "Marcar oportunidad como ganada" });
  expect(within(modal).getByText(/no confirma un pago/i)).toBeInTheDocument();
  await user.type(within(modal).getByLabelText("Motivo de cierre"), "Cliente aceptó");
  await user.click(within(modal).getByRole("button", { name: "Confirmar" }));

  expect(opps[0].status).toBe("won");
});

test("muestra plantillas de inicio cuando no hay embudos y permite crear en un clic", async () => {
  let createdName = "";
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
    if (u.pathname === "/pipelines" && method === "GET") return json(200, []);
    if (u.pathname === "/pipelines" && method === "POST") {
      createdName = body.name;
      return json(201, {
        id: "p-new",
        name: body.name,
        description: body.description,
        position: 0,
        is_archived: false,
        created_at: "2026-12-28T02:00:00Z",
        updated_at: "2026-12-28T02:00:00Z",
        stages: [
          { id: "s1", pipeline_id: "p-new", name: "Nuevo prospecto", position: 0, color: "slate", default_probability: 10 },
        ],
      });
    }
    return json(200, []);
  });

  renderApp("/embudos");
  const user = userEvent.setup();

  expect(await screen.findByText("Organiza tus ventas paso a paso")).toBeInTheDocument();
  expect(screen.getByText("Ventas por WhatsApp")).toBeInTheDocument();

  const buttons = screen.getAllByRole("button", { name: "Usar plantilla" });
  await user.click(buttons[0]);
  expect(createdName).toBe("Ventas por WhatsApp");
});
