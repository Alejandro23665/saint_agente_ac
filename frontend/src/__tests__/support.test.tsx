import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { App } from "../App";
import { storeSession } from "../api/client";
import type { TicketDetail } from "../api/support";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

const tenant = { id: "t1", name: "Negocio", slug: "negocio", role: "owner" };
const user = { id: "u1", email: "test@example.com", full_name: "Andre" };
const session = {
  access_token: "pase", expires_at: new Date(Date.now() + 900_000).toISOString(),
  user, tenants: [tenant], active_tenant: tenant,
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}
afterEach(() => { vi.restoreAllMocks(); storeSession(null); localStorage.clear(); sessionStorage.clear(); });

test("Soporte separa la nota privada, el borrador IA y el envío confirmado", async () => {
  const ticket: TicketDetail = {
    id: "s1", subject: "Consulta técnica", description: "Necesita instrucciones", contact_id: "k1",
    contact_name: "Cliente", conversation_id: "c1", opportunity_id: null, owner_user_id: "u1",
    owner_name: "Andre", category: "technical", priority: "normal", status: "new",
    created_at: "2026-12-28T04:00:00Z", updated_at: "2026-12-28T04:00:00Z",
    resolved_at: null, closed_at: null, events: [], events_next_offset: null,
  };
  const actions: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const path = new URL(String(input), "http://x").pathname;
    if (path === "/auth/refresh") return json(session);
    if (path === "/events") return new Response(null, { status: 503 });
    if (path === "/support/s1") return json(ticket);
    if (path === "/conversations/c1") return json({ id: "c1", status: "open", opted_out_at: null });
    if (path === "/customers/k1/conversations") return json({ items: [{ id: "c1", status: "open", created_at: ticket.created_at }], after: null });
    if (path === "/tenant/members") return json([{ user_id: "u1", full_name: "Andre", role: "owner" }]);
    if (path === "/support/s1/notes") {
      const body = JSON.parse(String(init?.body));
      actions.push("note:" + body.text);
      return json(ticket);
    }
    if (path === "/support/s1/suggest") {
      actions.push("suggest");
      return json({ category: "technical", summary: "Consulta técnica", suggested_reply: "Revisa la guía de uso.", requires_human: false, reason: null, sources: ["Manual"] });
    }
    if (path === "/support/s1/reply") {
      const body = JSON.parse(String(init?.body));
      actions.push("reply:" + body.text);
      return json({ message_id: "m1", conversation_id: "c1", queued_now: true }, 202);
    }
    return json([]);
  });
  const operator = userEvent.setup();
  render(<MemoryRouter initialEntries={["/soporte/s1"]}><SessionProvider><ToastProvider><App /></ToastProvider></SessionProvider></MemoryRouter>);
  await screen.findByRole("heading", { name: "Consulta técnica" });
  await operator.type(screen.getByLabelText("Nota visible solo para el equipo"), "Nota privada");
  await operator.click(screen.getByRole("button", { name: "Guardar nota interna" }));
  await waitFor(() => expect(actions).toEqual(["note:Nota privada"]));
  await operator.click(screen.getByRole("button", { name: "Analizar caso" }));
  await operator.click(within(await screen.findByRole("dialog", { name: "Consultar Saint" })).getByRole("button", { name: "Analizar y sugerir" }));
  const copy = await screen.findByRole("button", { name: "Usar como borrador" });
  await operator.click(copy);
  expect(screen.getByLabelText("Mensaje al cliente")).toHaveValue("Revisa la guía de uso.");
  expect(actions).toEqual(["note:Nota privada", "suggest"]);
  await operator.click(screen.getByRole("button", { name: "Revisar y enviar" }));
  expect(actions).toEqual(["note:Nota privada", "suggest"]);
  await operator.click(within(await screen.findByRole("dialog", { name: "Enviar respuesta al cliente" })).getByRole("button", { name: "Enviar mensaje" }));
  await waitFor(() => expect(actions).toEqual(["note:Nota privada", "suggest", "reply:Revisa la guía de uso."]));
});

test("crea un ticket desde la conversación seleccionada y permite abrir el caso existente", async () => {
  const customer = { id: "k1", name: "Cliente de prueba", phone: "+584120000000" };
  const created: TicketDetail = {
    id: "s2", subject: "Ayuda con producto", description: "Problema de uso", contact_id: "k1",
    contact_name: customer.name, conversation_id: "c1", opportunity_id: null, owner_user_id: "u1",
    owner_name: "Andre", category: "technical", priority: "normal", status: "new",
    created_at: "2026-12-28T04:00:00Z", updated_at: "2026-12-28T04:00:00Z",
    resolved_at: null, closed_at: null, events: [], events_next_offset: null,
  };
  let posted: Record<string, unknown> | null = null;
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input), "http://x");
    const path = url.pathname;
    if (path === "/auth/refresh") return json(session);
    if (path === "/events") return new Response(null, { status: 503 });
    if (path === "/support" && init?.method === "POST") {
      posted = JSON.parse(String(init.body)); return json(created, 201);
    }
    if (path === "/support") return json({ items: posted ? [created] : [], next_offset: null });
    if (path === "/support/s2") return json(created);
    if (path === "/customers") return json({ items: [customer], after: null });
    if (path === "/customers/k1") return json(customer);
    if (path === "/customers/k1/conversations") return json({ items: [{ id: "c1", status: "open", created_at: created.created_at }], after: null });
    if (path === "/conversations/c1") return json({ id: "c1", status: "open", opted_out_at: null });
    if (path === "/tenant/members") return json([{ user_id: "u1", full_name: "Andre", role: "owner" }]);
    return json([]);
  });
  const operator = userEvent.setup();
  render(<MemoryRouter initialEntries={["/soporte?cliente=k1&conversacion=c1"]}><SessionProvider><ToastProvider><App /></ToastProvider></SessionProvider></MemoryRouter>);
  await operator.click(await screen.findByRole("button", { name: "Nuevo ticket" }));
  const form = within(await screen.findByRole("dialog", { name: "Nuevo ticket" }));
  await operator.type(form.getByLabelText("Asunto"), created.subject);
  await operator.type(form.getByLabelText("Descripción del caso"), created.description);
  await operator.selectOptions(form.getByLabelText("Categoría"), "technical");
  expect(form.getByLabelText("Conversación vinculada")).toHaveValue("c1");
  await operator.click(form.getByRole("button", { name: "Crear ticket" }));
  await screen.findByRole("heading", { name: created.subject });
  expect(posted).toMatchObject({ contact_id: "k1", conversation_id: "c1", owner_user_id: "u1", subject: created.subject });
  await operator.click(screen.getByRole("link", { name: "← Soporte" }));
  await operator.click(await screen.findByRole("button", { name: "Nuevo ticket" }));
  const form2 = within(await screen.findByRole("dialog", { name: "Nuevo ticket" }));
  await operator.selectOptions(form2.getByLabelText("Cliente"), "k1");
  expect(await form2.findByText("Ya existe un caso activo para este cliente.")).toBeInTheDocument();
  expect(form2.queryByRole("button", { name: "Crear ticket" })).not.toBeInTheDocument();
});
