import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { storeSession } from "../api/client";
import type { Channel, Conversation } from "../api/types";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";
import { dayLabel, historyFiltersFromParams } from "../lib/inbox";

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const SESSION = {
  access_token: "pase",
  expires_at: new Date(Date.now() + 900_000).toISOString(),
  user: { id: "u1", email: "ana@negocio.com", full_name: "Ana", is_platform_admin: false },
  tenants: [{ id: "t1", name: "Sabor de Casa", slug: "sabor", role: "owner" }],
  active_tenant: { id: "t1", name: "Sabor de Casa", slug: "sabor", role: "owner" },
};

function conv(id: string, name: string, channel: Channel, over: Partial<Conversation> = {}): Conversation {
  return {
    id,
    status: "open",
    mode: "bot",
    contact: { id: `k${id}`, name, phone: channel === "whatsapp" ? "+584121111111" : null },
    number_id: "n1",
    number_phone: null,
    assigned: null,
    last_message: { text: `Mensaje de ${name}`, direction: "inbound" },
    last_message_at: new Date().toISOString(),
    waiting_reply: false,
    created_at: "2026-11-10T10:00:00Z",
    channel,
    ...over,
  };
}

function fakeApi(rows: Conversation[]) {
  const urls: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    urls.push(url);
    const u = new URL(url, "http://x");
    if (u.pathname === "/auth/refresh") return json(200, SESSION);
    if (u.pathname === "/events") return new Response(null, { status: 503 });
    if (u.pathname === "/conversations") {
      const status = u.searchParams.get("status") ?? "open";
      const channel = u.searchParams.get("channel");
      return json(
        200,
        rows.filter((c) => (status === "all" || c.status === status) && (!channel || c.channel === channel)),
      );
    }
    const match = /^\/conversations\/([^/]+)$/.exec(u.pathname);
    if (match) return json(200, rows.find(row => row.id === match[1]));
    if (u.pathname === "/conversations/counts") return json(200, { open: 1, waiting: 0, human: 0, mine: 0 });
    if (u.pathname === "/hours") return json(200, { days: {}, after_hours_message: null, open_now: true, timezone: "America/Caracas", can_edit: true });
    return json(200, []);
  });
  return urls;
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

test("la bandeja mezcla WhatsApp e Instagram y marca el canal de cada una", async () => {
  const urls = fakeApi([conv("1", "Pedro", "whatsapp"), conv("2", "Lucía", "instagram")]);
  renderAt("/bandeja");
  const pedro = await screen.findByRole("link", { name: /Pedro/ }, { timeout: 4000 });
  const lucia = await screen.findByRole("link", { name: /Lucía/ });
  expect(within(pedro).getByText("WhatsApp")).toBeInTheDocument();
  expect(within(lucia).getByText("Instagram")).toBeInTheDocument();

  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Buscar y filtrar" }));
  await user.selectOptions(screen.getByLabelText("Canal"), "instagram");
  await waitFor(() => expect(urls.some((u) => u.includes("channel=instagram"))).toBe(true));
  await waitFor(() => expect(screen.queryByRole("link", { name: /Pedro/ })).not.toBeInTheDocument());
  expect(screen.getByRole("link", { name: /Lucía/ })).toBeInTheDocument();
});

test("el historial trae abiertas y cerradas, y filtra por texto, canal y fechas", async () => {
  const urls = fakeApi([
    conv("1", "Pedro", "whatsapp"),
    conv("2", "Carlos", "instagram", { status: "closed", last_message_at: "2026-11-01T15:00:00Z" }),
  ]);
  renderAt("/historial");
  expect(await screen.findByRole("link", { name: /Pedro/ }, { timeout: 4000 })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Carlos/ })).toBeInTheDocument();
  expect(screen.getByText("Cerrada")).toBeInTheDocument();
  expect(urls.some((u) => u.startsWith("/conversations?") && u.includes("status=all"))).toBe(true);

  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Buscar y filtrar" }));
  await user.type(screen.getByLabelText("Buscar en el historial"), "factura");
  await waitFor(() => expect(urls.some((u) => u.includes("q=factura") && u.includes("in_messages=true"))).toBe(true));

  await user.click(screen.getByLabelText("Buscar también dentro de los mensajes"));
  await waitFor(() => expect(urls.at(-1)).not.toContain("in_messages"));

  await user.type(screen.getByLabelText("Desde"), "2026-11-01");
  await user.type(screen.getByLabelText("Hasta"), "2026-11-10");
  await waitFor(() => expect(urls.some((u) => u.includes("date_from=2026-11-01") && u.includes("date_to=2026-11-10"))).toBe(true));
});

test("los filtros del historial salen de la dirección y los días se etiquetan", () => {
  const filters = historyFiltersFromParams(new URLSearchParams("q=ana&channel=instagram&status=closed&from=2026-11-01&to=nada"));
  expect(filters).toEqual({
    status: "closed",
    channel: "instagram",
    q: "ana",
    in_messages: true,
    date_from: "2026-11-01",
    date_to: undefined,
  });
  expect(historyFiltersFromParams(new URLSearchParams("")).status).toBe("all");

  const now = new Date(2026, 10, 17, 12, 0, 0);
  expect(dayLabel(new Date(2026, 10, 17, 8, 0, 0).toISOString(), now)).toBe("Hoy");
  expect(dayLabel(new Date(2026, 10, 16, 23, 0, 0).toISOString(), now)).toBe("Ayer");
  expect(dayLabel(new Date(2026, 10, 10, 9, 0, 0).toISOString(), now)).toMatch(/noviembre/);
});
