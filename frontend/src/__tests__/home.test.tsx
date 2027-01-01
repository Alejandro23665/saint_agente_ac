import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { businessTime } from "../simple/HomeOverview";
import { App } from "../App";
import { storeSession } from "../api/client";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const TENANT = { id: "t1", name: "Panadería Prueba", slug: "panaderia", role: "owner" };
const SESSION = {
  access_token: "pase",
  expires_at: new Date(Date.now() + 900_000).toISOString(),
  user: { id: "u1", email: "andre@saint.ai", full_name: "Andre Pérez" },
  tenants: [TENANT],
  active_tenant: TENANT,
};

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function fakeApi(counts: unknown, responses: Record<string, unknown> = {}) {
  const urls: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    urls.push(url);
    const path = new URL(url, "http://x").pathname;
    if (path in responses) return json(200, responses[path]);
    if (path === "/auth/refresh") return json(200, SESSION);
    if (path === "/events") return new Response(null, { status: 503 });
    if (path === "/conversations/counts") return json(200, counts);
    if (path === "/hours") return json(200, { days: {}, after_hours_message: null, open_now: true, timezone: "America/Caracas", can_edit: true });
    if (path === "/agent") return json(200, { version: 1 });
    return json(200, []);
  });
  return urls;
}

afterEach(() => {
  vi.restoreAllMocks();
  storeSession(null);
  localStorage.clear();
});

test("Inicio muestra los contadores de todas las conversaciones abiertas, sin tope de 100", async () => {
  const urls = fakeApi({ open: 1250, waiting: 37, human: 4, mine: 2 });
  render(
    <MemoryRouter initialEntries={["/"]}>
      <SessionProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </SessionProvider>
    </MemoryRouter>,
  );
  const chatsLink = await screen.findByRole("link", { name: /Conversaciones/ });
  await waitFor(() => expect(chatsLink).toHaveTextContent("1250 abiertas"));
  expect(chatsLink).toHaveTextContent("37");
  expect(screen.queryByText("100+")).not.toBeInTheDocument();
  // Ya no se piden 100 conversaciones solo para contar.
  expect(urls.some((u) => u.includes("limit=100"))).toBe(false);
});

test("el encabezado muestra la navegación y abre las notificaciones con sus accesos", async () => {
  fakeApi({ open: 1, waiting: 3, human: 0, mine: 0 });
  render(
    <MemoryRouter initialEntries={["/"]}>
      <SessionProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </SessionProvider>
    </MemoryRouter>,
  );
  const user = userEvent.setup();
  expect(await screen.findByRole("navigation", { name: "Navegación rápida" })).toBeInTheDocument();
  expect(screen.getByText("Panadería Prueba")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: /Notificaciones/ }));
  const popover = await screen.findByRole("region", { name: "Notificaciones" });
  expect(within(popover).getByRole("link", { name: /3 conversaciones esperan respuesta/ })).toHaveAttribute(
    "href",
    "/bandeja",
  );
  expect(within(popover).getByRole("link", { name: /Conecta WhatsApp o Instagram/ })).toHaveAttribute(
    "href",
    "/cuenta/telefono",
  );
});

test("Inicio sin conversaciones permite buscar y personalizar accesos con teclado", async () => {
  fakeApi({ open: 0, waiting: 0, human: 0, mine: 0 });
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

  const home = within(await screen.findByRole("main"));
  expect(await home.findByRole("link", { name: /Conversaciones.*0 abiertas.*0 pendientes/ })).toHaveAttribute(
    "href",
    "/bandeja",
  );
  expect(home.getByText("Sin canales conectados")).toBeInTheDocument();
  expect(home.getByText("Faltan 3 pasos")).toBeInTheDocument();

  const search = home.getByRole("button", { name: /Qué necesitas hacer en Panadería Prueba/ });
  search.focus();
  await user.keyboard("{Enter}");
  expect(await screen.findByRole("dialog", { name: /Buscar o preguntarle a Saint/ })).toBeInTheDocument();
  await user.keyboard("{Escape}");
  expect(search).toHaveFocus();

  home.getByRole("button", { name: "Personalizar" }).focus();
  await user.keyboard("{Enter}");
  const pin = await screen.findByRole("checkbox", { name: "Control de calidad" });
  pin.focus();
  await user.keyboard(" {Escape}");
  expect(home.getByRole("link", { name: "Control de calidad" })).toHaveAttribute("href", "/calidad");
});

test("los pedidos se abren desde inicio y las dos navegaciones", async () => {
  fakeApi({ open: 4, waiting: 2, human: 0, mine: 0 });
  render(<MemoryRouter><SessionProvider><ToastProvider><App /></ToastProvider></SessionProvider></MemoryRouter>);
  const main = within(await screen.findByRole("main"));
  expect(main.getByRole("link", { name: /Pedidos pendientes/ })).toHaveAttribute("href", "/pedidos?estado=pending");
  for (const name of ["Secciones", "Navegación rápida"]) {
    expect(within(screen.getByRole("navigation", { name })).getByRole("link", {name: "Pedidos"})).toHaveAttribute("href", "/pedidos");
  }
  await userEvent.click(main.getByRole("link", { name: /Pedidos pendientes/ }));
  expect(await screen.findByLabelText("Filtrar pedidos por estado")).toHaveValue("pending");
  expect(await screen.findByText("No hay pedidos con este filtro.")).toBeVisible();
});

test("el horizonte usa la hora del negocio y contempla el cambio de fecha", () => {
  const instant = new Date("2026-03-01T02:30:00Z");
  expect(businessTime(instant, "America/Caracas")).toMatchObject({ period:"night", day:"2026-02-28" });
  expect(businessTime(instant, "Asia/Tokyo").period).toBe("morning");
  expect(businessTime(instant, "Australia/Sydney").period).toBe("afternoon");
  expect(() => businessTime(instant, "zona-desconocida")).not.toThrow();
});

test("el resumen prioriza al cliente en espera y muestra consumo y pagos por separado", async () => {
  const day = businessTime(new Date(), "America/Caracas").day;
  fakeApi({ open:1, waiting:1 }, {
    "/tenant": { ...TENANT, timezone:"America/Caracas" },
    "/usage": { tracking_since:day, days:[{day, ai_replies:4, inbound_messages:7}] },
    "/conversations": [{id:"chat-1", status:"open", contact:{name:"Marta"}, waiting_reply:true, last_message:{text:"¿Queda pan?"}}],
    "/orders": [{id:"o1", order_number:"PV-9", contact_name:"Diego", payment_confirmed:true, total:"75", currency:"USD"}],
  });
  render(<MemoryRouter><SessionProvider><ToastProvider><App /></ToastProvider></SessionProvider></MemoryRouter>);
  const main = within(await screen.findByRole("main"));
  expect(await main.findByRole("link", {name:"Responder a Marta"})).toHaveAttribute("href", "/bandeja/chat-1?waiting=1");
  expect(await main.findByText("Hoy recibiste 7 mensajes y Saint generó 4 respuestas.")).toBeVisible();
  expect(main.getByRole("progressbar", {name:"Pedidos con pago verificado"})).toHaveValue(1);
  expect(main.getByRole("link", {name:/Diego/})).toHaveAttribute("href","/pedidos?estado=pending&pedido=o1");
});

test("el equipo de atención no consulta el consumo y puede revisar un pedido concreto", async () => {
  const member = { ...TENANT, role:"agent" };
  const urls = fakeApi({ open:0, waiting:0 }, {
    "/auth/refresh": { ...SESSION, active_tenant:member, tenants:[member] },
    "/orders": ["PV-3","PV-4"].map((order_number, i) => ({
      id:"id-"+i, order_number, status:"pending", contact_name:"Diego", payment_confirmed:false,
      total:"75", currency:"USD", items_snapshot:[],
    })),
  });
  render(<MemoryRouter><SessionProvider><ToastProvider><App /></ToastProvider></SessionProvider></MemoryRouter>);
  const link = await screen.findByRole("link", {name:"Revisar pedido PV-3"});
  expect(urls.some(url => url.startsWith("/usage"))).toBe(false);
  await userEvent.click(link);
  expect(await screen.findByRole("complementary", { name: "PV-3" })).toBeVisible();
  expect(screen.queryByText("PV-4")).toBeNull();
  await userEvent.click(screen.getByRole("link",{name:"Ver todos los pedidos"}));
  expect(await screen.findByText("PV-4")).toBeVisible();
});
