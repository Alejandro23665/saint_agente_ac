import { render, screen, waitFor, within, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { App } from "../App";
import { storeSession } from "../api/client";
import type { AgendaSettings, Detail } from "../api/agenda";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";
import { localDay } from "../pages/Agenda";

const tenant = { id: "t1", name: "Negocio", slug: "negocio", role: "owner" };
const session = {
  access_token: "pase", expires_at: new Date(Date.now() + 900_000).toISOString(),
  user: { id: "u1", email: "test@example.com", full_name: "Andre" }, tenants: [tenant], active_tenant: tenant,
};
const cfg: AgendaSettings = { enabled: true, ai_booking: true, ai_auto_confirm: false,
  min_notice_minutes: 0, max_days: 30, days: { mon: [["09:00", "17:00"]] }, exceptions: {},
  timezone: "America/Caracas", can_edit: true };
const service = { id: "s1", name: "Consulta", description: "", duration_minutes: 30,
  buffer_minutes: 15, is_active: true, archived_at: null };
const customer = { id: "k1", name: "Cliente de prueba", phone: "+584120000000" };
const start = new Date(Date.now() + 2 * 86400_000).toISOString();
const end = new Date(new Date(start).getTime() + 30 * 60_000).toISOString();
const appointment: Detail = {
  id: "a1", contact_id: "k1", contact_name: customer.name, conversation_id: "c1", service_id: "s1", service_name: "Consulta",
  starts_at: start, ends_at: end, timezone: cfg.timezone, status: "confirmed", source: "panel",
  created_at: start, updated_at: start, events: [],
};
function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}
afterEach(() => { vi.restoreAllMocks(); storeSession(null); localStorage.clear(); sessionStorage.clear(); });
function shell(url: string) {
  render(<MemoryRouter initialEntries={[url]}><SessionProvider><ToastProvider><App /></ToastProvider></SessionProvider></MemoryRouter>);
}

test("la agenda se abre desde una conversación y confirma un espacio real", async () => {
  let posted: Record<string, unknown> | undefined;
  let changed: Record<string, unknown> | undefined;
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const path = new URL(String(input), "http://x").pathname;
    if (path === "/auth/refresh") return json(session);
    if (path === "/events") return new Response(null, { status: 503 });
    if (path === "/appointments/settings") return json(cfg);
    if (path === "/appointments/services") return json([service]);
    if (path === "/appointments/slots") return json([{ starts_at: start, ends_at: end }]);
    if (path === "/appointments" && init?.method === "POST") {
      posted = JSON.parse(String(init.body)); return json(appointment, 201);
    }
    if (path === "/appointments") return json({ items: posted ? [appointment] : [], next_offset: null });
    if (path === "/appointments/a1") return json(appointment);
    if (path === "/appointments/a1/status") {
      changed = JSON.parse(String(init?.body)); return json({ ...appointment, status: "cancelled" });
    }
    if (path === "/customers") return json({ items: [customer], after: null });
    if (path === "/customers/k1") return json(customer);
    if (path === "/customers/k1/conversations") return json({ items: [{ id: "c1", status: "open", created_at: start }], after: null });
    return json([]);
  });
  const operator = userEvent.setup();
  shell("/agenda?cliente=k1&conversacion=c1");
  const create = await screen.findByRole("button", { name: "Nueva cita" });
  await waitFor(() => expect(create).toBeEnabled());
  await operator.click(create);
  const form = within(await screen.findByRole("dialog", { name: "Nueva cita" }));
  expect(form.getByLabelText("Conversación (opcional)")).toHaveValue("c1");
  await operator.selectOptions(form.getByLabelText("Servicio"), "s1");
  fireEvent.change(form.getByLabelText(/Fecha/), { target: { value: localDay(start, cfg.timezone) } });
  const slot = within(await form.findByRole("group", { name: "Espacios disponibles" })).getByRole("button");
  await operator.click(slot);
  const confirm = form.getByRole("button", { name: "Confirmar cita" });
  await waitFor(() => expect(confirm).toBeEnabled());
  await operator.click(confirm);
  const detail = within(await screen.findByRole("dialog", { name: "Detalle de cita" }));
  await detail.findByRole("heading", { name: "Consulta" });
  expect(posted).toMatchObject({ contact_id: "k1", conversation_id: "c1", service_id: "s1", starts_at: start });
  await operator.click(detail.getByRole("button", { name: "Cancelar cita" }));
  expect(changed).toBeUndefined();
  const decision = within(await screen.findByRole("dialog", { name: "Actualizar cita" }));
  await operator.click(decision.getByRole("button", { name: "Confirmar cambio" }));
  await waitFor(() => expect(changed).toMatchObject({ status: "cancelled", expected_updated_at: start }));
});

test("la disponibilidad se presenta en zona de negocio y agentes no pueden editarla", async () => {
  vi.spyOn(globalThis, "fetch").mockImplementation(async input => {
    const path = new URL(String(input), "http://x").pathname;
    if (path === "/auth/refresh") return json(session);
    if (path === "/events") return new Response(null, { status: 503 });
    if (path === "/appointments/settings") return json({ ...cfg, can_edit: false });
    if (path === "/appointments/services") return json([service]);
    if (path === "/appointments") return json({ items: [], next_offset: null });
    return json([]);
  });
  const operator = userEvent.setup();
  shell("/agenda");
  await operator.click(await screen.findByRole("button", { name: "Disponibilidad" }));
  expect(await screen.findByText("America/Caracas")).toBeInTheDocument();
  expect(screen.getByRole("switch", { name: /Aceptar nuevas citas/ })).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Guardar disponibilidad" })).not.toBeInTheDocument();
  expect(localDay("2026-12-29T02:00:00Z", cfg.timezone)).toBe("2026-12-28");
});
