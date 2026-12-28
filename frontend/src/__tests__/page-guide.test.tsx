import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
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

function renderApp(path: string) {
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

test("el botón flotante abajo a la izquierda abre la guía contextual de la pantalla actual", async () => {
  const tenant = { id: "ten1", name: "Panadería Prueba", slug: "panaderia", role: "owner" };
  const session = {
    access_token: "pase",
    expires_at: new Date(Date.now() + 900_000).toISOString(),
    user: ME,
    tenants: [tenant],
    active_tenant: tenant,
  };

  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const u = new URL(String(input), "http://x");
    if (u.pathname === "/auth/refresh") return json(200, session);
    if (u.pathname === "/auth/me/appearance") return json(200, { photo: null, theme: "saint", compact: false });
    if (u.pathname === "/events") return new Response(null, { status: 503 });
    return json(200, []);
  });

  renderApp("/embudos");
  const user = userEvent.setup();

  const guideBtn = await screen.findByRole("button", { name: "Guía de Embudos de ventas" });
  await user.click(guideBtn);

  const modal = await screen.findByRole("dialog", { name: "Guía: Embudos de ventas" });
  expect(within(modal).getByText(/Cómo funciona paso a paso/)).toBeInTheDocument();
  expect(within(modal).getByText(/no confirma un pago/i)).toBeInTheDocument();
});
