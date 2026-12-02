import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import type { RegistrationLink } from "../api/types";
import { SessionProvider } from "../auth/session";
import { ToastProvider } from "../components/Toast";

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function link(overrides: Partial<RegistrationLink> = {}): RegistrationLink {
  return {
    id: "l1",
    plan: "pro",
    expires_at: new Date(Date.now() + 86_400_000).toISOString(),
    created_at: new Date().toISOString(),
    used_at: null,
    used_tenant_name: null,
    ...overrides,
  };
}

interface World {
  links: RegistrationLink[];
  calls: { method: string; url: string }[];
}

function fakeApi(w: World) {
  const tenant = { id: "t1", name: "Saint", slug: "saint", role: "owner" };
  const session = {
    access_token: "pase",
    expires_at: new Date(Date.now() + 900_000).toISOString(),
    user: { id: "u1", email: "staff@saint.ai", full_name: "Staff", is_platform_admin: true },
    tenants: [tenant],
    active_tenant: tenant,
  };
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    w.calls.push({ method, url });

    if (url === "/auth/refresh") return json(200, session);
    if (url === "/events") return new Response(null, { status: 503 });
    if (url === "/admin/registration-links" && method === "GET") return json(200, w.links);
    if (url === "/admin/registration-links" && method === "POST") {
      const created = { ...link({ id: "l2", plan: "básico" }), link: "http://panel/registro#abc123tokenlargo456" };
      w.links.push(created);
      return json(201, created);
    }
    if (url.startsWith("/admin/registration-links/") && method === "DELETE") {
      w.links = w.links.filter((l) => !url.endsWith(l.id));
      return json(204, null);
    }
    if (url.startsWith("/conversations/counts")) return json(200, { open: 0, waiting: 0, human: 0, mine: 0 });
    if (url.startsWith("/numbers")) return json(200, []);
    if (url === "/knowledge") return json(200, []);
    if (url.startsWith("/hours")) return json(200, { days: {}, after_hours_message: null, timezone: "America/Caracas", open_now: true, can_edit: true });
    return json(200, {});
  });
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/admin/enlaces"]}>
      <SessionProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </SessionProvider>
    </MemoryRouter>,
  );
}

test("el personal ve y crea enlaces de registro", async () => {
  const w: World = { links: [link()], calls: [] };
  fakeApi(w);
  const user = userEvent.setup();
  renderPage();

  expect(await screen.findByRole("heading", { name: "Enlaces de registro" })).toBeInTheDocument();
  expect(await screen.findByText("Disponible")).toBeInTheDocument();

  await user.type(screen.getByLabelText("Plan (opcional)"), "básico");
  await user.click(screen.getByRole("button", { name: "Crear enlace" }));

  const created = await screen.findByText("http://panel/registro#abc123tokenlargo456");
  expect(created).toBeInTheDocument();
});

test("un enlace usado muestra el negocio", async () => {
  const w: World = { links: [link({ used_at: new Date().toISOString(), used_tenant_name: "Panadería Nueva" })], calls: [] };
  fakeApi(w);
  renderPage();
  expect(await screen.findByText("Usado")).toBeInTheDocument();
  expect(screen.getByText(/Panadería Nueva/)).toBeInTheDocument();
});

test("anular un enlace pide confirmación", async () => {
  const w: World = { links: [link()], calls: [] };
  fakeApi(w);
  const user = userEvent.setup();
  renderPage();

  await screen.findByText("Disponible");
  await user.click(screen.getByRole("button", { name: /Anular/ }));
  expect(await screen.findByText("Anular el enlace")).toBeInTheDocument();
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));

  await waitFor(() => expect(w.calls.some((c) => c.method === "DELETE")).toBe(true));
});
