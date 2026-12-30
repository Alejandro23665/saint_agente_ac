import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import type { CommercialAnalyticsReport } from "../api/analytics";
import { storeSession } from "../api/client";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const ME = { id: "u1", email: "andre@saint.ai", full_name: "Andre Pérez", is_platform_admin: false };

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderApp(path = "/analiticas") {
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

const SAMPLE_REPORT: CommercialAnalyticsReport = {
  timezone: "America/Caracas",
  generated_at: "2026-12-29T21:00:00Z",
  filters: {
    date_from: "2026-12-01",
    date_to: "2026-12-29",
    pipeline_id: "p1",
    channel: null,
    owner_user_id: null,
    agent_id: null,
  },
  filters_meta: {
    pipelines: [{ id: "p1", label: "Ventas principales" }],
    owners: [{ id: "u1", label: "Andre Pérez" }],
    agents: [{ id: "a1", label: "Asistente Ventas" }],
    channels: [
      { id: "whatsapp", label: "WhatsApp" },
      { id: "instagram", label: "Instagram" },
    ],
  },
  opportunities: {
    created_in_period: 12,
    open_in_period: 5,
    open_total_current: 7,
    won_in_period: 4,
    lost_in_period: 3,
    win_rate_pct: 57.1,
    estimated_open_value_by_currency: [{ currency: "USD", amount: 1850, is_estimated: true }],
    estimated_won_value_by_currency: [{ currency: "USD", amount: 920, is_estimated: true }],
    opportunities_without_value: 1,
    disclaimer:
      "Los montos mostrados corresponden a valores estimados de oportunidades; marcar una oportunidad como ganada no representa ingresos reales ni confirma un pago.",
    data_status: "partial",
  },
  funnel: {
    pipeline_id: "p1",
    pipeline_name: "Ventas principales",
    stages: [
      {
        stage_id: "s1",
        stage_name: "Nuevo prospecto",
        color: "slate",
        position: 0,
        current_open_count: 4,
        entered_count: 12,
        conversion_from_previous_pct: null,
        avg_hours_in_stage: 6.5,
        duration_samples: 8,
      },
      {
        stage_id: "s2",
        stage_name: "Propuesta enviada",
        color: "indigo",
        position: 1,
        current_open_count: 3,
        entered_count: 6,
        conversion_from_previous_pct: 50.0,
        avg_hours_in_stage: 18.2,
        duration_samples: 4,
      },
    ],
    data_status: "complete",
    note: "Embudo «Ventas principales»: conversión deduplicada por oportunidad.",
  },
  response_time: {
    conversations_with_inbound: 20,
    conversations_replied: 19,
    conversations_unreplied: 1,
    avg_first_response_seconds: 45,
    median_first_response_seconds: 22,
    avg_bot_response_seconds: 15,
    avg_human_response_seconds: 180,
    data_status: "partial",
    note: "Calculado entre el primer mensaje entrante y la primera respuesta saliente.",
  },
  followups: {
    total_in_period: 10,
    pending_review: 1,
    scheduled: 2,
    sent: 5,
    cancelled: 2,
    failed: 0,
    by_trigger: { conversation_no_reply: 6, opportunity_inactive: 4 },
    by_channel: { whatsapp: 8, instagram: 2 },
    data_status: "complete",
    note: "Seguimientos creados en el periodo.",
  },
  appointments: {
    total_in_period: 6,
    requested: 1,
    confirmed: 2,
    completed: 2,
    cancelled: 1,
    no_show: 0,
    by_source: { panel: 4, ai: 2 },
    completion_rate_pct: 66.7,
    data_status: "complete",
    note: "Citas agrupadas por fecha programada.",
  },
  quotes_and_orders: {
    quotes_created: 8,
    quotes_draft: 2,
    quotes_sent: 3,
    quotes_accepted: 2,
    quotes_rejected: 1,
    quotes_expired: 0,
    quotes_cancelled: 0,
    acceptance_rate_pct: 33.3,
    quoted_amount_by_currency: [{ currency: "USD", amount: 2400, is_estimated: true }],
    accepted_amount_by_currency: [{ currency: "USD", amount: 900, is_estimated: true }],
    orders_created: 2,
    orders_by_status: {
      pending: 1,
      confirmed: 1,
      in_progress: 0,
      ready: 0,
      delivered: 0,
      cancelled: 0,
    },
    orders_payment_confirmed_count: 0,
    disclaimer:
      "Las cotizaciones no son facturas fiscales y registrar o entregar un pedido no confirma un pago salvo verificación externa autorizada.",
    data_status: "complete",
  },
  campaigns: {
    campaigns_in_period: 2,
    by_status: { draft: 1, scheduled: 0, running: 0, paused: 0, completed: 1, cancelled: 0 },
    recipients_total: 40,
    pending: 0,
    accepted: 38,
    delivered: 35,
    read: 20,
    replied: 6,
    failed: 2,
    skipped: 0,
    cancelled: 0,
    delivery_rate_pct: 92.1,
    read_rate_pct: 57.1,
    attribution_available: false,
    attribution_note:
      "Atribución de ingresos o cierres por campaña no disponible: Saint solo muestra estados confirmados por el canal.",
    data_status: "complete",
    note: "Estados separados estrictamente.",
  },
  breakdowns: {
    by_channel: [
      {
        channel: "whatsapp",
        conversations: 18,
        avg_first_response_seconds: 38,
        opportunities_created: 10,
        opportunities_won: 3,
        followups_sent: 5,
      },
    ],
    by_owner: [
      {
        user_id: "u1",
        name: "Andre Pérez",
        opportunities_open: 5,
        opportunities_won: 4,
        opportunities_lost: 2,
        estimated_won_by_currency: [{ currency: "USD", amount: 920, is_estimated: true }],
        conversations_assigned: 14,
      },
    ],
    by_agent: [
      {
        agent_id: "a1",
        name: "Asistente Ventas",
        conversations: 16,
        handoffs_to_human: 3,
        avg_first_response_seconds: 15,
      },
    ],
    daily_series: [
      {
        day: "2026-12-28",
        conversations: 4,
        opportunities_created: 2,
        opportunities_won: 1,
        appointments: 1,
        quotes_created: 1,
      },
      {
        day: "2026-12-29",
        conversations: 6,
        opportunities_created: 3,
        opportunities_won: 1,
        appointments: 2,
        quotes_created: 2,
      },
    ],
  },
  weekly_audit: {
    top_intents: [{ label: "precio", count: 8 }],
    top_loss_reasons: [{ label: "Precio alto", count: 2 }],
    unanswered_questions: ["¿Hacen envíos los domingos?"],
    negative_sentiment_count: 1,
    handoff_requested_count: 3,
    recommendations: [
      {
        title: "Completa la base de conocimiento",
        detail: "Se detectó 1 pregunta pendiente en conversaciones del periodo.",
        target_path: "/agente/contenido",
        action_label: "Ir a Conocimiento",
      },
    ],
  },
  definitions: [
    {
      key: "opportunities",
      label: "Oportunidades y valor estimado",
      source: "sales_opportunities",
      period_basis: "created_at / closed_at",
      status: "partial",
      note: "Valores estimados por moneda.",
    },
  ],
};

test("muestra analíticas comerciales, advierte valores estimados y cambia entre dimensiones", async () => {
  const tenant = { id: "t1", name: "Panadería Sol", slug: "sol", role: "owner" as const };
  const session = {
    access_token: "tok",
    expires_at: new Date(Date.now() + 900_000).toISOString(),
    user: ME,
    tenants: [tenant],
    active_tenant: tenant,
  };

  const analyticsCalls: string[] = [];

  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const u = new URL(String(input), "http://x");
    if (u.pathname === "/auth/refresh") return json(200, session);
    if (u.pathname === "/events") return new Response(null, { status: 503 });
    if (u.pathname === "/analytics/commercial") {
      analyticsCalls.push(u.pathname + u.search);
      return json(200, SAMPLE_REPORT);
    }
    if (u.pathname === "/tenant") return json(200, { id: "t1", name: "Panadería Sol", timezone: "America/Caracas" });
    return json(200, []);
  });

  renderApp("/analiticas");
  const user = userEvent.setup();

  expect(await screen.findByRole("heading", { name: "Analíticas comerciales" })).toBeInTheDocument();
  expect(await screen.findByText("Propuesta enviada")).toBeInTheDocument();
  expect(screen.getByText(/no representa ingresos reales ni confirma un pago/i)).toBeInTheDocument();
  expect(screen.getByText(/Atribución de ingresos o cierres por campaña no disponible/i)).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Auditor comercial inteligente" })).toBeInTheDocument();
  expect(screen.getByText(/¿Hacen envíos los domingos\?/)).toBeInTheDocument();

  // Cambiar a pestaña Por responsable y Por agente IA
  await user.click(screen.getByRole("button", { name: "Por responsable" }));
  expect(screen.getByRole("cell", { name: "Andre Pérez" })).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Por agente IA" }));
  expect(screen.getByRole("cell", { name: "Asistente Ventas" })).toBeInTheDocument();

  // Aplicar filtro de canal dispara una nueva consulta con channel=whatsapp
  await user.selectOptions(screen.getByLabelText("Canal / Origen"), "whatsapp");
  expect(analyticsCalls.some((u) => u.includes("channel=whatsapp"))).toBe(true);
});
