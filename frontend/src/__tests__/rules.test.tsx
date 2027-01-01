import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { storeSession } from "../api/client";
import type { AutomationRule, RuleExecution } from "../api/rules";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const ME = { id: "u1", email: "andre@saint.ai", full_name: "Andre Pérez" };

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderApp(path = "/reglas") {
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

test("crea una regla visual CUANDO -> ENTONCES, la simula y aprueba una ejecución pendiente", async () => {
  let rules: AutomationRule[] = [];
  let executions: RuleExecution[] = [
    {
      id: "ex1",
      rule_id: "r1",
      conversation_id: "c1",
      contact_id: "k1",
      trigger_event: "inbound_message",
      status: "pending_confirmation",
      is_simulation: false,
      matched_conditions: [],
      action_results: [],
      error: null,
      executed_by: null,
      confirmed_by: null,
      confirmed_at: null,
      created_at: "2026-12-28T01:00:00Z",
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
    if (u.pathname === "/customers/tags") return json(200, [{ id: "t1", name: "Interesado" }]);
    if (u.pathname === "/rules" && method === "GET") return json(200, rules);
    if (u.pathname === "/rules" && method === "POST") {
      const created: AutomationRule = {
        id: "r1",
        ...body,
        agent_id: null,
        created_by: "u1",
        updated_by: "u1",
        created_at: "2026-12-28T01:00:00Z",
        updated_at: "2026-12-28T01:00:00Z",
      };
      rules = [created];
      return json(201, created);
    }
    if (u.pathname === "/rules/r1/simulate" && method === "POST") {
      return json(200, {
        rule_id: "r1",
        rule_name: "Precios",
        matched: true,
        condition_logic: "all",
        evaluated_conditions: [],
        planned_actions: [
          {
            tool: "create_task",
            label: "Crear tarea con vencimiento",
            args: { body: "Llamar", due_days: 1 },
            requires_confirmation: false,
          },
        ],
        blocked_reason: null,
      });
    }
    if (u.pathname === "/rules/executions" && method === "GET") return json(200, executions);
    if (u.pathname === "/rules/executions/ex1/approve" && method === "POST") {
      executions = executions.map((ex) => (ex.id === "ex1" ? { ...ex, status: "approved" } : ex));
      return json(200, executions[0]);
    }
    return json(200, []);
  });

  renderApp("/reglas");
  const user = userEvent.setup();

  await user.click(await screen.findByRole("button", { name: "Nueva regla" }));
  const dialog = await screen.findByRole("dialog", { name: "Nueva regla" });
  await user.type(within(dialog).getByLabelText("Nombre de la regla"), "Precios");
  await user.type(within(dialog).getByLabelText("Descripción de la tarea"), "Llamar al cliente");
  await user.click(within(dialog).getByRole("button", { name: "Crear regla" }));

  expect(await screen.findByText("Precios")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Simular" }));
  const simDialog = await screen.findByRole("complementary", { name: "Simular: Precios" });
  await user.click(within(simDialog).getByRole("button", { name: "Ejecutar simulación" }));
  expect(await within(simDialog).findByText("Coincide — se ejecutaría")).toBeInTheDocument();
  await user.click(within(simDialog).getByRole("button", { name: "Cerrar detalle" }));

  await user.click(screen.getByRole("button", { name: "Registro de ejecuciones" }));
  expect(await screen.findByText("Pendiente de confirmación")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Aprobar" }));
  expect(await screen.findByText("Aprobada")).toBeInTheDocument();
});
