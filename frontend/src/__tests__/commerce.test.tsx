import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { storeSession } from "../api/client";
import type { Quote, QuoteDetail, SalesOrder } from "../api/commerce";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const ME = { id: "u1", email: "andre@saint.ai", full_name: "Andre Pérez" };

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderApp(path = "/cotizaciones") {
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

test("muestra cotización aceptada, vista imprimible no fiscal y conversión a pedido", async () => {
  const quotes: Quote[] = [
    {
      id: "q1",
      quote_number: "COT-2026-0001",
      contact_id: "k1",
      contact_name: "Elena Compradora",
      opportunity_id: null,
      opportunity_title: null,
      conversation_id: null,
      title: "Propuesta evento",
      status: "accepted",
      version: 2,
      currency: "USD",
      subtotal: "200.00",
      discount_amount: "0.00",
      tax_rate: "0.00",
      tax_amount: "0.00",
      total: "200.00",
      valid_until: "2027-01-15",
      notes: null,
      requires_human_approval: true,
      approved_by: "u1",
      approved_at: "2026-12-28T10:00:00Z",
      sent_by: "u1",
      sent_at: "2026-12-28T10:05:00Z",
      source: "panel",
      order_id: null,
      created_at: "2026-12-28T10:00:00Z",
      updated_at: "2026-12-28T10:05:00Z",
    },
  ];
  const detail: QuoteDetail = {
    ...quotes[0],
    tenant_name: "Panadería Central",
    contact_phone: "+584121110001",
    contact_email: null,
    disclaimer:
      "Documento informativo: esta cotización comercial NO constituye una factura fiscal ni confirma la recepción de un pago.",
    items: [
      {
        id: "i1",
        catalog_item_id: null,
        position: 0,
        name: "Pack 50 panes",
        description: null,
        quantity: "2.00",
        unit_price: "100.00",
        discount_amount: "0.00",
        line_total: "200.00",
      },
    ],
    versions: [],
  };
  let orders: SalesOrder[] = [];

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
      if (url.includes("/customers")) return json(200, { items: [], has_more: false });
      if (url.includes("/catalog")) return json(200, []);
      if (url.endsWith("/quotes/q1") && method === "GET") return json(200, detail);
      if (url.endsWith("/quotes/q1/order") && method === "POST") {
        const order: SalesOrder = {
          id: "ord1",
          order_number: "PED-2026-0001",
          quote_id: "q1",
          quote_number: "COT-2026-0001",
          contact_id: "k1",
          contact_name: "Elena Compradora",
          opportunity_id: null,
          opportunity_title: null,
          conversation_id: null,
          status: "pending",
          currency: "USD",
          subtotal: "200.00",
          discount_amount: "0.00",
          tax_amount: "0.00",
          total: "200.00",
          items_snapshot: [
            { name: "Pack 50 panes", quantity: "2.00", unit_price: "100.00", line_total: "200.00" },
          ],
          operational_notes: null,
          payment_confirmed: false,
          created_at: "2026-12-28T11:00:00Z",
          updated_at: "2026-12-28T11:00:00Z",
        };
        orders = [order];
        return json(201, order);
      }
      if (url.endsWith("/quotes") || url.includes("/quotes?")) return json(200, quotes);
      if (url.endsWith("/orders") || url.includes("/orders?")) return json(200, orders);
      return json(200, {});
    }),
  );

  renderApp("/cotizaciones");

  expect(await screen.findByText(/COT-2026-0001/)).toBeInTheDocument();
  const user = userEvent.setup();

  // Ver vista imprimible y aviso no fiscal
  await user.click(screen.getByRole("button", { name: "Ver detalle" }));
  const panel = await screen.findByRole("complementary", { name: /COT-2026-0001/ });
  await user.click(await within(panel).findByRole("button", { name: "Ver documento / Imprimir" }));
  const modal = await screen.findByRole("dialog", { name: /COT-2026-0001/ });
  expect(within(modal).getByText(/NO constituye una factura fiscal/)).toBeInTheDocument();
  await user.click(within(modal).getAllByRole("button", { name: "Cerrar" })[0]);

  // Convertir en pedido operativo sin confirmar pago
  await user.click(screen.getByRole("button", { name: "Convertir en pedido" }));
  expect(await screen.findByRole("button", { name: "PED-2026-0001" })).toBeInTheDocument();
  expect(screen.getByText("Pago sin confirmar")).toBeInTheDocument();
});
