import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import type { AdminTenant, AdminUser } from "../api/types";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeTenant(overrides: Partial<AdminTenant> = {}): AdminTenant {
  return {
    id: "t-demo",
    name: "Panadería Demo",
    slug: "panaderia-demo",
    business_type: "Restaurantes y gastronomía",
    country_code: "VE",
    timezone: "America/Caracas",
    is_active: true,
    subscription_status: "demo",
    effective_status: "demo",
    bot_allowed: true,
    plan: null,
    trial_ends_at: new Date(Date.now() + 5 * 86_400_000).toISOString(),
    paid_until: null,
    days_left: 5,
    demo_ai_limit: 150,
    ai_replies_total: 12,
    whatsapp_connected: 1,
    instagram_connected: 0,
    owner_name: "Ana Pérez",
    owner_email: "ana@panaderia.com",
    admin_notes: null,
    created_at: new Date().toISOString(),
    ...overrides,
  };
}

test("un Superadmin sin negocios propios entra directo al Panel Superadmin y gestiona pagos", async () => {
  const tenants: AdminTenant[] = [
    makeTenant(),
    makeTenant({
      id: "t-impago",
      name: "Tienda Morosa",
      slug: "tienda-morosa",
      subscription_status: "suspended",
      effective_status: "suspended",
      bot_allowed: false,
      owner_email: "moroso@tienda.com",
    }),
  ];
  const session = {
    access_token: "pase-admin",
    expires_at: new Date(Date.now() + 900_000).toISOString(),
    user: { id: "u-staff", email: "staff@saint.ai", full_name: "Staff", is_platform_admin: true },
    tenants: [],
    active_tenant: null,
  };

  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (url === "/auth/refresh") return json(200, session);
    if (url === "/admin/tenants" && method === "GET") return json(200, tenants);
    if (url === "/admin/tenants/t-demo" && method === "PATCH") {
      const updated = makeTenant({
        subscription_status: "active",
        effective_status: "active",
        plan: "Pro",
      });
      tenants[0] = updated;
      return json(200, updated);
    }
    return json(200, []);
  });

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

  expect(await screen.findByRole("heading", { name: "Negocios y suscripciones" })).toBeInTheDocument();
  expect(await screen.findByText("Panadería Demo")).toBeInTheDocument();
  expect(screen.getByText("Tienda Morosa")).toBeInTheDocument();

  // Filtrar por impago
  await user.click(screen.getByRole("button", { name: /Impago \/ Vencidos/ }));
  expect(screen.queryByText("Panadería Demo")).not.toBeInTheDocument();
  expect(screen.getByText("Tienda Morosa")).toBeInTheDocument();

  // Volver a todos y marcar Panadería Demo como pagada
  await user.click(screen.getByRole("button", { name: /Todos/ }));
  const row = screen.getByText("Panadería Demo").closest("tr")!;
  await user.click(within(row).getByRole("button", { name: "Gestionar" }));
  const dialog = await screen.findByRole("dialog");
  await user.click(within(dialog).getByRole("button", { name: /Activar pago/ }));
  await user.click(within(dialog).getByRole("button", { name: "Guardar cambios" }));

  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(await screen.findByText("Activo por pago")).toBeInTheDocument();
});

test("el cliente con Demo vencida ve el banner de aviso en el panel", async () => {
  const tenant = { id: "t1", name: "Mi Negocio", slug: "mi-negocio", role: "owner" };
  const session = {
    access_token: "pase",
    expires_at: new Date(Date.now() + 900_000).toISOString(),
    user: { id: "u1", email: "dueno@negocio.com", full_name: "Carlos", is_platform_admin: false },
    tenants: [tenant],
    active_tenant: tenant,
  };

  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    if (url === "/auth/refresh") return json(200, session);
    if (url === "/events") return new Response(null, { status: 503 });
    if (url === "/tenant") {
      return json(200, {
        ...tenant,
        country_code: "VE",
        timezone: "America/Caracas",
        my_role: "owner",
        can_edit: true,
        can_manage_members: true,
        subscription: {
          effective_status: "demo_expired",
          subscription_status: "demo",
          bot_allowed: false,
          plan: null,
          trial_ends_at: new Date(Date.now() - 86_400_000).toISOString(),
          paid_until: null,
          days_left: 0,
          ai_replies_used: 20,
          demo_ai_limit: 150,
          billing_contact_url: "https://wa.me/584120000000",
        },
      });
    }
    if (url.startsWith("/conversations/counts")) return json(200, { open: 0, waiting: 0, human: 0, mine: 0 });
    if (url.startsWith("/numbers")) return json(200, []);
    if (url === "/knowledge") return json(200, []);
    if (url === "/tenant/members") return json(200, []);
    if (url.startsWith("/hours")) return json(200, { days: {}, after_hours_message: null, timezone: "America/Caracas", open_now: true, can_edit: true });
    if (url === "/agent") return json(200, { name: "Bot", instructions: "Hola", model: "x", version: 1, updated_at: new Date().toISOString(), can_edit: true });
    return json(200, {});
  });

  render(
    <MemoryRouter initialEntries={["/"]}>
      <SessionProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </SessionProvider>
    </MemoryRouter>,
  );

  expect(await screen.findByText(/El agente está pausado por estado de suscripción/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Estado de tu asistente/ })).toHaveAttribute(
    "href",
    "/consumo",
  );
});

test("Superadmin puede restablecer contraseña desde la pestaña Usuarios", async () => {
  const users: AdminUser[] = [
    {
      id: "u-cli",
      email: "olvidado@negocio.com",
      full_name: "Pedro Olvido",
      is_active: true,
      is_platform_admin: false,
      last_login_at: null,
      created_at: new Date().toISOString(),
      tenant_names: "Panadería Demo",
    },
  ];
  const session = {
    access_token: "pase-admin",
    expires_at: new Date(Date.now() + 900_000).toISOString(),
    user: { id: "u-staff", email: "staff@saint.ai", full_name: "Staff", is_platform_admin: true },
    tenants: [],
    active_tenant: null,
  };

  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (url === "/auth/refresh") return json(200, session);
    if (url.startsWith("/admin/users") && method === "GET") return json(200, users);
    if (url === "/admin/users/u-cli/reset-password" && method === "POST") {
      return json(200, { email: "olvidado@negocio.com", temporary_password: "TempClave12345" });
    }
    return json(200, []);
  });

  const user = userEvent.setup();
  render(
    <MemoryRouter initialEntries={["/admin/usuarios"]}>
      <SessionProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </SessionProvider>
    </MemoryRouter>,
  );

  expect(await screen.findByText("Pedro Olvido")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: /Restablecer clave/ }));
  const dialog = await screen.findByRole("dialog");
  await user.click(within(dialog).getByRole("button", { name: "Generar contraseña temporal" }));

  expect(await screen.findByText("TempClave12345")).toBeInTheDocument();
});
