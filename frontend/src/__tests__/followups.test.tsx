import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { storeSession } from "../api/client";
import type { FollowupCounts, FollowupJob, FollowupRule } from "../api/followups";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const ME = { id: "u1", email: "andre@saint.ai", full_name: "Andre Pérez" };

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderApp(path = "/seguimientos") {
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

test("muestra seguimientos por revisar, permite editar y aprobar, y crear una regla", async () => {
  let rules: FollowupRule[] = [
    {
      id: "r1",
      name: "Recordatorio 24 h",
      description: "Seguimiento suave",
      is_active: true,
      trigger_type: "conversation_no_reply",
      pipeline_id: null,
      pipeline_name: null,
      stage_id: null,
      stage_name: null,
      channels: ["whatsapp"],
      delay_minutes: 1440,
      respect_business_hours: true,
      schedule_window_start: "09:00",
      schedule_window_end: "18:00",
      message_template: "Hola {nombre}, ¿te ayudamos con tu pedido?",
      requires_review: true,
      max_per_target: 1,
      cooldown_hours: 24,
      max_attempts: 3,
      pending_count: 1,
      sent_count: 2,
      created_at: "2026-12-28T02:00:00Z",
      updated_at: "2026-12-28T02:00:00Z",
    },
  ];
  let jobs: FollowupJob[] = [
    {
      id: "j1",
      rule_id: "r1",
      rule_name: "Recordatorio 24 h",
      contact_id: "k1",
      contact_name: "Carlos Gómez",
      conversation_id: "c1",
      opportunity_id: null,
      opportunity_title: null,
      outbound_message_id: null,
      channel: "whatsapp",
      trigger_type: "conversation_no_reply",
      step_number: 1,
      status: "pending_review",
      rendered_body: "Hola Carlos, ¿te ayudamos con tu pedido?",
      scheduled_for: "2026-12-28T15:00:00Z",
      attempts: 0,
      max_attempts: 3,
      last_error: null,
      cancel_reason: null,
      reviewed_by: null,
      reviewed_at: null,
      sent_at: null,
      created_at: "2026-12-28T12:00:00Z",
      updated_at: "2026-12-28T12:00:00Z",
    },
  ];

  const counts = (): FollowupCounts => ({
    pending_review: jobs.filter((j) => j.status === "pending_review").length,
    scheduled: jobs.filter((j) => j.status === "scheduled").length,
    sending: 0,
    sent: 2,
    cancelled: 0,
    failed: 0,
    active_rules: rules.filter((r) => r.is_active).length,
    total_rules: rules.length,
  });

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
      if (url.endsWith("/tenant")) return json(200, { id: "t1", name: "Panadería Central", timezone: "America/Caracas" });
      if (url.endsWith("/pipelines") || url.includes("/pipelines?")) return json(200, []);
      if (url.endsWith("/followups/counts")) return json(200, counts());
      if (url.endsWith("/followups/rules") && method === "GET") return json(200, rules);
      if (url.endsWith("/followups/rules") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}"));
        const created: FollowupRule = {
          ...rules[0],
          id: "r2",
          name: body.name,
          message_template: body.message_template,
          pending_count: 0,
          sent_count: 0,
        };
        rules = [created, ...rules];
        return json(201, created);
      }
      if (url.includes("/followups/j1/approve") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}"));
        jobs = jobs.map((j) =>
          j.id === "j1" ? { ...j, status: "scheduled", rendered_body: body.message } : j,
        );
        return json(200, jobs[0]);
      }
      if (url.endsWith("/followups") || url.includes("/followups?")) return json(200, jobs);
      return json(200, {});
    }),
  );

  renderApp("/seguimientos");

  expect(await screen.findByText("Carlos Gómez")).toBeInTheDocument();
  const user = userEvent.setup();

  // Revisar, editar y aprobar seguimiento pendiente
  await user.click(screen.getByRole("button", { name: "Revisar y aprobar" }));
  const reviewDialog = await screen.findByRole("dialog", { name: "Revisar mensaje de seguimiento" });
  const textarea = within(reviewDialog).getByLabelText("Texto a enviar");
  await user.clear(textarea);
  await user.type(textarea, "Hola Carlos, ¿confirmamos tu pedido?");
  await user.click(within(reviewDialog).getByRole("button", { name: "Aprobar y programar" }));

  expect(await screen.findByText("Hola Carlos, ¿confirmamos tu pedido?")).toBeInTheDocument();

  // Crear nueva regla
  await user.click(screen.getByRole("button", { name: "Nueva regla" }));
  const ruleDialog = await screen.findByRole("dialog", { name: "Nueva regla de seguimiento" });
  await user.type(within(ruleDialog).getByLabelText("Nombre de la regla"), "Seguimiento 48 h");
  await user.click(within(ruleDialog).getByRole("button", { name: "Guardar regla" }));

  await user.click(screen.getByRole("tab", { name: /Reglas/ }));
  expect(await screen.findByText("Seguimiento 48 h")).toBeInTheDocument();
});
