import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import type { WhatsAppCampaign, WhatsAppTemplate } from "../api/campaigns";
import { storeSession } from "../api/client";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const ME = { id: "u1", email: "andre@saint.ai", full_name: "Andre Pérez" };

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderApp(path = "/campanas") {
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

test("crea plantilla, calcula audiencia y crea borrador de campaña sin enviar", async () => {
  let templates: WhatsAppTemplate[] = [
    {
      id: "tpl1",
      channel_instance_id: null,
      name: "promo_vip",
      language: "es",
      category: "marketing",
      header_text: null,
      body_text: "Hola {{1}}, tenemos promo.",
      footer_text: null,
      variables: ["var_1"],
      meta_template_id: null,
      meta_status: "pending",
      meta_rejection_reason: null,
      last_synced_at: null,
      created_at: "2026-12-28T02:00:00Z",
      updated_at: "2026-12-28T02:00:00Z",
    },
  ];
  let campaignsList: WhatsAppCampaign[] = [];

  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const method = init?.method ?? "GET";
      if (url.endsWith("/auth/refresh")) {
        return json(200, {
          access_token: "tok",
          expires_in: 900,
          user: ME,
          active_tenant: { id: "t1", name: "Panadería Central", role: "owner" },
          tenants: [{ id: "t1", name: "Panadería Central", role: "owner" }],
        });
      }
      if (url.endsWith("/events")) return new Response("", { status: 200 });
      if (url.endsWith("/conversations/counts")) return json(200, { open: 1, waiting: 0, closed: 0 });
      if (url.endsWith("/numbers")) return json(200, []);
      if (url.endsWith("/instagram")) return json(200, []);
      if (url.endsWith("/agent")) return json(200, { version: 2, name: "Saint" });
      if (url.endsWith("/knowledge")) return json(200, []);
      if (url.endsWith("/tenant")) return json(200, { id: "t1", name: "Panadería Central" });
      if (url.endsWith("/campaigns/templates") && method === "GET") return json(200, templates);
      if (url.endsWith("/campaigns/audience/preview") && method === "POST") {
        return json(200, {
          eligible: 12,
          excluded_opted_out: 2,
          excluded_no_consent: 5,
          excluded_blocked: 0,
          excluded_no_phone: 1,
          excluded_duplicate: 1,
          excluded_cooldown: 0,
          sample_contacts: [],
        });
      }
      if (url.endsWith("/campaigns") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}"));
        const created: WhatsAppCampaign = {
          id: "camp1",
          name: body.name,
          description: body.description ?? null,
          template_id: body.template_id,
          template_name: "promo_vip",
          template_meta_status: "pending",
          channel_instance_id: null,
          channel_provider: null,
          channel_identifier: null,
          status: "draft",
          audience_filters: body.audience_filters ?? {},
          audience_snapshot: { eligible: 12, excluded_no_consent: 5, excluded_opted_out: 2 },
          variable_mapping: {},
          scheduled_for: null,
          rate_limit_per_minute: 30,
          contact_cooldown_hours: 72,
          max_recipients: null,
          created_by: "u1",
          approved_by: null,
          approved_at: null,
          scheduled_by: null,
          scheduled_at: null,
          paused_by: null,
          paused_at: null,
          cancelled_by: null,
          cancelled_at: null,
          started_at: null,
          completed_at: null,
          metrics: {
            total: 0,
            pending: 0,
            accepted: 0,
            delivered: 0,
            read: 0,
            replied: 0,
            failed: 0,
            skipped: 0,
            cancelled: 0,
          },
          created_at: "2026-12-28T10:00:00Z",
          updated_at: "2026-12-28T10:00:00Z",
        };
        campaignsList = [created, ...campaignsList];
        return json(201, created);
      }
      if (url.endsWith("/campaigns") || url.includes("/campaigns?")) return json(200, campaignsList);
      return json(200, {});
    }),
  );

  renderApp("/campanas");

  expect(await screen.findByText("Campañas de WhatsApp")).toBeInTheDocument();
  const user = userEvent.setup();

  await user.click(screen.getByRole("button", { name: "Nueva campaña" }));
  const dialog = await screen.findByRole("dialog", { name: "Nuevo borrador de campaña" });
  await user.type(within(dialog).getByLabelText("Nombre de la campaña"), "Lanzamiento Enero");
  await user.click(within(dialog).getByRole("button", { name: "Calcular audiencia" }));
  expect(await within(dialog).findByText("Elegibles: 12")).toBeInTheDocument();

  await user.click(within(dialog).getByRole("button", { name: "Guardar borrador" }));
  expect(await screen.findByText("Lanzamiento Enero")).toBeInTheDocument();
  expect(screen.getByText("Aceptados (API)")).toBeInTheDocument();
  expect(screen.getByText("Entregados")).toBeInTheDocument();
  expect(screen.getByText("Leídos")).toBeInTheDocument();
});
